#!/usr/bin/env python3
"""
Production fixture sync pipeline for Fútbol Libre.
- Uses API-Football v3 (https://v3.football.api-sports.io) via FOOTBALL_API_KEY env var.
- Stores normalized fixtures, overrides, change history, and sync logs in SQLite (data/football.db).
- Enforces server-side response caching, rate limits, exponential backoff, and graceful fallback.
- Never fabricates live scores or match statuses.
- Exports clean static JSON snapshots to data/matches.json and data/health.json for GitHub Pages.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import espn_source  # noqa: E402  (free, keyless fixtures source)

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "football.db"
SCHEMA_PATH = ROOT / "scripts" / "schema.sql"
COMPETITIONS_PATH = ROOT / "data" / "competitions.json"
OVERRIDES_PATH = ROOT / "data" / "overrides.json"
MATCHES_OUT = ROOT / "data" / "matches.json"
HEALTH_OUT = ROOT / "data" / "health.json"
CACHE_DIR = ROOT / ".cache" / "api"
EXPORT_DAYS_BACK = 3
EXPORT_DAYS_AHEAD = 10

STATUS_LABELS: dict[str, str] = {
    "TBD": "Por confirmar",
    "NS": "Programado",
    "1H": "En juego (1T)",
    "HT": "Descanso",
    "2H": "En juego (2T)",
    "ET": "Prórroga",
    "BT": "Descanso prórroga",
    "P": "Penales",
    "FT": "Finalizado",
    "AET": "Finalizado (Prórroga)",
    "PEN": "Finalizado (Penales)",
    "PST": "Aplazado",
    "CANC": "Cancelado",
    "ABD": "Suspendido",
    "SUSP": "Suspendido",
    "INT": "Interrumpido",
    "AWD": "Resultado oficial",
    "WO": "Walkover",
}

LIVE_STATUSES = {"1H", "HT", "2H", "ET", "BT", "P", "INT"}
FINISHED_STATUSES = {"FT", "AET", "PEN", "AWD", "WO"}
DISRUPTED_STATUSES = {"PST", "CANC", "ABD", "SUSP", "TBD"}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def short_es_date(iso_str: str) -> str:
    months = [
        "ene.", "feb.", "mar.", "abr.", "may.", "jun.",
        "jul.", "ago.", "sep.", "oct.", "nov.", "dic.",
    ]
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    return f"{dt.day} {months[dt.month - 1]} {dt.year}"


def normalize_status(code: str | None) -> tuple[str, str]:
    c = (code or "NS").strip().upper()
    if c not in STATUS_LABELS:
        c = "NS"
    return c, STATUS_LABELS[c]


def connect_db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    return conn


def load_competitions(conn: sqlite3.Connection) -> dict[str, Any]:
    cfg = json.loads(COMPETITIONS_PATH.read_text(encoding="utf-8"))
    now = utc_now_iso()
    for comp in cfg["competitions"]:
        conn.execute(
            """
            INSERT INTO competitions (id, provider, provider_id, name, country, season, enabled, official_url, default_channel, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              provider = excluded.provider,
              provider_id = excluded.provider_id,
              name = excluded.name,
              country = excluded.country,
              season = excluded.season,
              enabled = excluded.enabled,
              official_url = excluded.official_url,
              default_channel = excluded.default_channel,
              updated_at = excluded.updated_at
            """,
            (
                comp["id"],
                cfg["provider"],
                comp["providerId"],
                comp["name"],
                comp["country"],
                comp["season"],
                1 if comp.get("enabled", True) else 0,
                comp["officialUrl"],
                comp["defaultChannel"],
                now,
            ),
        )
    conn.commit()
    return cfg


def seed_from_existing_json(conn: sqlite3.Connection) -> int:
    count = conn.execute("SELECT COUNT(*) FROM fixtures").fetchone()[0]
    if count > 0 or not MATCHES_OUT.exists():
        return 0

    payload = json.loads(MATCHES_OUT.read_text(encoding="utf-8"))
    now = utc_now_iso()
    inserted = 0
    for m in payload.get("matches", []):
        comp_id = m.get("competitionId") or m.get("competition", "premier-league").lower().replace(" ", "-")
        code, label = normalize_status(m.get("statusCode", "NS"))
        conn.execute(
            """
            INSERT OR IGNORE INTO fixtures (
              id, provider, provider_id, competition_id, competition, round, kickoff_utc,
              home_team, away_team, status_code, status_label, elapsed_min,
              home_score, away_score, channel_hint, official_url, watch_url,
              embed_url, allow_embed, source_name, source_url, first_seen_at, last_synced_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                m["id"],
                "manual-verified",
                m["id"],
                comp_id,
                m["competition"],
                m.get("round"),
                m["kickoffUtc"],
                m["home"],
                m["away"],
                code,
                label,
                m.get("elapsed"),
                m.get("homeScore"),
                m.get("awayScore"),
                m.get("channelHint"),
                m["officialUrl"],
                m.get("watchUrl") or m["officialUrl"],
                m.get("embedUrl"),
                1 if m.get("allowEmbed") else 0,
                payload.get("sourceName", "Fuente oficial"),
                payload.get("sourceUrl", m["officialUrl"]),
                now,
                payload.get("updatedAt", now),
            ),
        )
        inserted += 1
    conn.commit()
    return inserted


def sync_admin_overrides(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    if not OVERRIDES_PATH.exists():
        return {}
    raw = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    overrides: dict[str, dict[str, Any]] = raw.get("overrides", {})
    now = utc_now_iso()
    conn.execute("DELETE FROM admin_overrides")
    for fid, entry in overrides.items():
        patch = entry.get("patch", {})
        conn.execute(
            """
            INSERT INTO admin_overrides (fixture_id, reason, updated_by, updated_at, patch_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                fid,
                entry.get("reason", "Manual correction"),
                entry.get("updatedBy", "admin"),
                entry.get("updatedAt", now),
                json.dumps(patch, ensure_ascii=False),
            ),
        )
        apply_override_to_fixture(conn, fid, patch, entry.get("reason"))
    conn.commit()
    return overrides


def apply_override_to_fixture(
    conn: sqlite3.Connection, fixture_id: str, patch: dict[str, Any], reason: str | None = None
) -> None:
    row = conn.execute("SELECT id FROM fixtures WHERE id = ?", (fixture_id,)).fetchone()
    if not row:
        return
    allowed = {
        "kickoffUtc": "kickoff_utc",
        "statusCode": "status_code",
        "statusLabel": "status_label",
        "homeScore": "home_score",
        "awayScore": "away_score",
        "homeEtScore": "home_et_score",
        "awayEtScore": "away_et_score",
        "homePenScore": "home_pen_score",
        "awayPenScore": "away_pen_score",
        "channelHint": "channel_hint",
        "officialUrl": "official_url",
        "watchUrl": "watch_url",
        "embedUrl": "embed_url",
        "allowEmbed": "allow_embed",
        "notes": "notes",
    }
    sets = ["is_overridden = 1"]
    params: list[Any] = []
    if "statusCode" in patch and "statusLabel" not in patch:
        c, l = normalize_status(patch["statusCode"])
        patch = {**patch, "statusCode": c, "statusLabel": l}
    for k, col in allowed.items():
        if k in patch:
            val = patch[k]
            if k == "allowEmbed":
                val = 1 if val else 0
            sets.append(f"{col} = ?")
            params.append(val)
    if reason and "notes" not in patch:
        sets.append("notes = ?")
        params.append(reason)
    params.append(fixture_id)
    conn.execute(f"UPDATE fixtures SET {', '.join(sets)} WHERE id = ?", params)


def cached_api_get(
    base_url: str,
    endpoint: str,
    query: dict[str, Any],
    api_key: str,
    ttl_seconds: int,
    max_retries: int,
    min_delay: float,
) -> tuple[dict[str, Any], bool]:
    """Returns (payload, used_network)."""
    qs = urllib.parse.urlencode(sorted(query.items()))
    url = f"{base_url}{endpoint}?{qs}"
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / f"{hashlib.sha256(url.encode()).hexdigest()}.json"

    if cache_file.exists():
        age = time.time() - cache_file.stat().st_mtime
        if age < ttl_seconds:
            return json.loads(cache_file.read_text(encoding="utf-8")), False

    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        time.sleep(min_delay * attempt)
        req = urllib.request.Request(
            url,
            headers={
                "x-apisports-key": api_key,
                "Accept": "application/json",
                "User-Agent": "FutbolLibreSync/1.0 (+https://futbol-libre-live.github.io/)",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                cache_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                return data, True
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                time.sleep(2 ** attempt)
                continue
            raise
        except Exception as e:
            last_err = e
            if attempt < max_retries:
                time.sleep(2 ** attempt)
                continue
            raise
    raise RuntimeError(f"Request failed after {max_retries} attempts: {last_err}")


def upsert_api_fixture(
    conn: sqlite3.Connection, comp: dict[str, Any], item: dict[str, Any], now: str
) -> tuple[bool, int]:
    fx = item["fixture"]
    lg = item["league"]
    teams = item["teams"]
    goals = item.get("goals") or {}
    score = item.get("score") or {}
    et = score.get("extratime") or {}
    pen = score.get("penalty") or {}

    provider_id = str(fx["id"])
    fid = f"af-{provider_id}"
    kickoff = datetime.fromisoformat(fx["date"].replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    status_code, status_label = normalize_status((fx.get("status") or {}).get("short"))
    elapsed = (fx.get("status") or {}).get("elapsed")
    venue = (fx.get("venue") or {}).get("name")

    existing = conn.execute("SELECT * FROM fixtures WHERE id = ?", (fid,)).fetchone()
    if existing and existing["is_overridden"]:
        return False, 0

    changed = 0
    if existing:
        tracked = {
            "kickoff_utc": kickoff,
            "status_code": status_code,
            "home_score": goals.get("home"),
            "away_score": goals.get("away"),
        }
        for col, new_val in tracked.items():
            old_val = existing[col]
            if str(old_val) != str(new_val):
                conn.execute(
                    "INSERT INTO fixture_changes (fixture_id, field_name, old_value, new_value, changed_at) VALUES (?, ?, ?, ?, ?)",
                    (fid, col, None if old_val is None else str(old_val), None if new_val is None else str(new_val), now),
                )
                changed += 1

    conn.execute(
        """
        INSERT INTO fixtures (
          id, provider, provider_id, competition_id, competition, round, kickoff_utc,
          home_team, away_team, status_code, status_label, elapsed_min,
          home_score, away_score, home_et_score, away_et_score, home_pen_score, away_pen_score,
          venue, channel_hint, official_url, watch_url,
          source_name, source_url, first_seen_at, last_synced_at
        ) VALUES (?, 'api-football', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'API-Football v3', 'https://www.api-football.com/', ?, ?)
        ON CONFLICT(id) DO UPDATE SET
          round = excluded.round,
          kickoff_utc = excluded.kickoff_utc,
          home_team = excluded.home_team,
          away_team = excluded.away_team,
          status_code = excluded.status_code,
          status_label = excluded.status_label,
          elapsed_min = excluded.elapsed_min,
          home_score = excluded.home_score,
          away_score = excluded.away_score,
          home_et_score = excluded.home_et_score,
          away_et_score = excluded.away_et_score,
          home_pen_score = excluded.home_pen_score,
          away_pen_score = excluded.away_pen_score,
          venue = excluded.venue,
          last_synced_at = excluded.last_synced_at
        WHERE fixtures.is_overridden = 0
        """,
        (
            fid,
            provider_id,
            comp["id"],
            comp["name"],
            lg.get("round"),
            kickoff,
            teams["home"]["name"],
            teams["away"]["name"],
            status_code,
            status_label,
            elapsed,
            goals.get("home"),
            goals.get("away"),
            et.get("home"),
            et.get("away"),
            pen.get("home"),
            pen.get("away"),
            venue,
            comp["defaultChannel"],
            comp["officialUrl"],
            comp["officialUrl"],
            now,
            now,
        ),
    )
    return True, changed


def upsert_espn_fixture(conn: sqlite3.Connection, comp: dict[str, Any], fx: dict[str, Any], now: str) -> tuple[bool, int]:
    """Same storage rules as API-Football: overrides win, every tracked change is logged."""
    fid = f"espn-{fx['providerId']}"
    code, label = normalize_status(fx["statusCode"])
    existing = conn.execute("SELECT * FROM fixtures WHERE id = ?", (fid,)).fetchone()
    if existing and existing["is_overridden"]:
        return False, 0
    changed = 0
    if existing:
        for col, new_val in {"kickoff_utc": fx["kickoffUtc"], "status_code": code,
                             "home_score": fx["homeScore"], "away_score": fx["awayScore"]}.items():
            if str(existing[col]) != str(new_val):
                conn.execute(
                    "INSERT INTO fixture_changes (fixture_id, field_name, old_value, new_value, changed_at) VALUES (?, ?, ?, ?, ?)",
                    (fid, col, None if existing[col] is None else str(existing[col]), None if new_val is None else str(new_val), now),
                )
                changed += 1
    conn.execute(
        """
        INSERT INTO fixtures (
          id, provider, provider_id, competition_id, competition, round, kickoff_utc,
          home_team, away_team, status_code, status_label, elapsed_min,
          home_score, away_score, home_pen_score, away_pen_score,
          venue, channel_hint, official_url, watch_url,
          source_name, source_url, first_seen_at, last_synced_at
        ) VALUES (?, 'espn', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
          round = COALESCE(excluded.round, fixtures.round),
          kickoff_utc = excluded.kickoff_utc,
          home_team = excluded.home_team,
          away_team = excluded.away_team,
          status_code = excluded.status_code,
          status_label = excluded.status_label,
          elapsed_min = excluded.elapsed_min,
          home_score = excluded.home_score,
          away_score = excluded.away_score,
          home_pen_score = excluded.home_pen_score,
          away_pen_score = excluded.away_pen_score,
          venue = COALESCE(excluded.venue, fixtures.venue),
          channel_hint = excluded.channel_hint,
          official_url = excluded.official_url,
          watch_url = excluded.watch_url,
          source_name = excluded.source_name,
          last_synced_at = excluded.last_synced_at
        WHERE fixtures.is_overridden = 0
        """,
        (
            fid, fx["providerId"], comp["id"], comp["name"], fx.get("round"), fx["kickoffUtc"],
            fx["home"], fx["away"], code, label, fx.get("elapsed"),
            fx["homeScore"], fx["awayScore"], fx.get("homePenScore"), fx.get("awayPenScore"),
            fx.get("venue"), comp["defaultChannel"], comp["officialUrl"], comp["officialUrl"],
            espn_source.SOURCE_NAME, espn_source.SOURCE_URL, now, now,
        ),
    )
    return True, changed


def drop_superseded_rows(conn: sqlite3.Connection) -> int:
    """Remove old hand-entered rows once a live provider row exists for the same match (keeps overrides)."""
    cur = conn.execute(
        """
        DELETE FROM fixtures
        WHERE provider = 'manual-verified' AND is_overridden = 0
          AND EXISTS (
            SELECT 1 FROM fixtures p
            WHERE p.provider IN ('espn', 'api-football')
              AND p.competition_id = fixtures.competition_id
              AND lower(p.home_team) = lower(fixtures.home_team)
              AND lower(p.away_team) = lower(fixtures.away_team)
              AND substr(p.kickoff_utc, 1, 10) = substr(fixtures.kickoff_utc, 1, 10)
          )
        """
    )
    return cur.rowcount


def build_health_report(conn: sqlite3.Connection, sync_status: str, now_iso: str) -> dict[str, Any]:
    rows = conn.execute("SELECT * FROM fixtures").fetchall()
    now = datetime.now(timezone.utc)

    duplicates = conn.execute(
        """
        SELECT competition_id, home_team, away_team, substr(kickoff_utc, 1, 10) AS day, COUNT(*) AS cnt
        FROM fixtures
        GROUP BY competition_id, home_team, away_team, day
        HAVING cnt > 1
        """
    ).fetchall()

    missing_fields = [
        r["id"] for r in rows if not r["kickoff_utc"] or not r["home_team"] or not r["away_team"] or not r["competition"]
    ]
    outdated_unsettled = [
        r["id"]
        for r in rows
        if r["status_code"] in ({"NS"} | LIVE_STATUSES)
        and datetime.fromisoformat(r["kickoff_utc"].replace("Z", "+00:00")) < now - timedelta(hours=3)
    ]
    upcoming = [
        r["id"]
        for r in rows
        if datetime.fromisoformat(r["kickoff_utc"].replace("Z", "+00:00")) >= now - timedelta(hours=2)
    ]
    recent_syncs = [
        dict(r)
        for r in conn.execute(
            "SELECT provider, started_at, finished_at, status, requests_used, fixtures_upserted, fixtures_changed, error_message FROM sync_runs ORDER BY id DESC LIMIT 5"
        ).fetchall()
    ]

    return {
        "checkedAt": now_iso,
        "lastSyncStatus": sync_status,
        "totalFixtures": len(rows),
        "upcomingFixtures": len(upcoming),
        "overriddenFixtures": sum(1 for r in rows if r["is_overridden"]),
        "duplicateGroups": [dict(d) for d in duplicates],
        "missingRequiredFields": missing_fields,
        "outdatedUnsettledFixtures": outdated_unsettled,
        "recentSyncRuns": recent_syncs,
        "healthy": len(duplicates) == 0 and len(missing_fields) == 0,
    }


def export_matches_json(conn: sqlite3.Connection, now_iso: str) -> None:
    d0, d1 = espn_source.iter_window(EXPORT_DAYS_BACK, EXPORT_DAYS_AHEAD)
    rows = conn.execute(
        "SELECT * FROM fixtures WHERE substr(kickoff_utc, 1, 10) BETWEEN ? AND ? "
        "ORDER BY kickoff_utc ASC, competition ASC, home_team ASC",
        (d0.isoformat(), d1.isoformat()),
    ).fetchall()

    sources = sorted({r["source_name"] for r in rows})
    source_name = sources[0] if len(sources) == 1 else "ESPN, API-Football y calendarios oficiales"
    source_url = rows[0]["source_url"] if rows else "https://www.premierleague.com/en/matches"

    matches = []
    for r in rows:
        matches.append(
            {
                "id": r["id"],
                "competitionId": r["competition_id"],
                "kickoffUtc": r["kickoff_utc"],
                "competition": r["competition"],
                "round": r["round"] or "",
                "home": r["home_team"],
                "away": r["away_team"],
                "statusCode": r["status_code"],
                "statusLabel": r["status_label"],
                "elapsed": r["elapsed_min"],
                "homeScore": r["home_score"],
                "awayScore": r["away_score"],
                "homeEtScore": r["home_et_score"],
                "awayEtScore": r["away_et_score"],
                "homePenScore": r["home_pen_score"],
                "awayPenScore": r["away_pen_score"],
                "venue": r["venue"],
                "officialUrl": r["official_url"],
                "channelHint": r["channel_hint"] or "Consultar operador oficial de tu país",
                "embedUrl": r["embed_url"],
                "allowEmbed": bool(r["allow_embed"]),
                "watchUrl": r["watch_url"] or r["official_url"],
                "watchLabel": "Ficha oficial",
                "overridden": bool(r["is_overridden"]),
                "notes": r["notes"],
                "sourceName": r["source_name"],
            }
        )

    payload = {
        "updatedAt": now_iso,
        "verifiedDateLabel": short_es_date(now_iso),
        "sourceName": source_name,
        "sourceUrl": source_url,
        "notes": "Horarios en UTC convertidos a tu zona horaria local. Marcadores mostrados únicamente cuando están verificados.",
        "matches": matches,
    }
    MATCHES_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    started = utc_now_iso()
    conn = connect_db()
    cfg = load_competitions(conn)
    seeded = seed_from_existing_json(conn)
    sync_admin_overrides(conn)

    api_key = os.environ.get("FOOTBALL_API_KEY", "").strip()
    rate_cfg = cfg.get("rateLimit", {})
    requests_used = 0
    upserted = 0
    changed_total = 0
    errors: list[str] = []
    status = "skipped_no_key"
    provider_used = cfg["provider"]

    if api_key:
        status = "ok"
        today = datetime.now(timezone.utc).date()
        date_from = (today - timedelta(days=1)).isoformat()
        date_to = (today + timedelta(days=7)).isoformat()
        max_reqs = int(rate_cfg.get("maxRequestsPerRun", 20))
        ttl = int(rate_cfg.get("cacheTtlSeconds", 900))
        max_retries = int(rate_cfg.get("maxRetries", 3))
        min_delay = float(rate_cfg.get("minDelaySeconds", 1.0))

        for comp in cfg["competitions"]:
            if not comp.get("enabled", True):
                continue
            if requests_used >= max_reqs:
                errors.append("Budget guard: maxRequestsPerRun reached")
                status = "partial"
                break
            try:
                data, used_net = cached_api_get(
                    cfg["apiBaseUrl"],
                    "/fixtures",
                    {
                        "league": comp["providerId"],
                        "season": comp["season"],
                        "from": date_from,
                        "to": date_to,
                        "timezone": "UTC",
                    },
                    api_key=api_key,
                    ttl_seconds=ttl,
                    max_retries=max_retries,
                    min_delay=min_delay,
                )
                if used_net:
                    requests_used += 1
                if data.get("errors"):
                    errors.append(f"{comp['id']}: {data['errors']}")
                    status = "partial"
                    continue
                for item in data.get("response", []):
                    did_upsert, c = upsert_api_fixture(conn, comp, item, started)
                    if did_upsert:
                        upserted += 1
                        changed_total += c
                conn.commit()
            except Exception as exc:
                errors.append(f"{comp['id']}: {exc}")
                status = "partial" if upserted > 0 else "failed"

        # Re-apply admin overrides so human corrections always take precedence
        sync_admin_overrides(conn)
    else:
        free = cfg.get("freeSource", {})
        status = "ok"
        provider_used = "espn"
        d0, d1 = espn_source.iter_window(int(free.get("daysBack", 3)), int(free.get("daysAhead", 10)))
        print(f"INFO: FOOTBALL_API_KEY not set. Using free ESPN public scoreboard ({d0} .. {d1}).")
        for comp in cfg["competitions"]:
            if not comp.get("enabled", True) or not comp.get("espnSlug"):
                continue
            try:
                fixtures, used = espn_source.fetch_league(
                    comp["espnSlug"], d0, d1,
                    ttl=int(free.get("cacheTtlSeconds", 600)),
                    min_delay=float(free.get("minDelaySeconds", 0.6)),
                    retries=int(free.get("maxRetries", 3)),
                )
                requests_used += used
                for fx in fixtures:
                    did, c = upsert_espn_fixture(conn, comp, fx, started)
                    upserted += int(did)
                    changed_total += c
                conn.commit()
                print(f"  {comp['name']}: {len(fixtures)} fixtures")
            except Exception as exc:
                errors.append(f"{comp['id']}: {exc}")
                status = "partial"
        if upserted == 0:
            status = "failed"
        else:
            removed = drop_superseded_rows(conn)
            if removed:
                print(f"  replaced {removed} hand-entered rows with live ESPN rows")
        sync_admin_overrides(conn)
        conn.commit()

    finished = utc_now_iso()
    conn.execute(
        """
        INSERT INTO sync_runs (provider, started_at, finished_at, status, requests_used, fixtures_upserted, fixtures_changed, error_message)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            provider_used,
            started,
            finished,
            status,
            requests_used,
            upserted,
            changed_total,
            "; ".join(errors) if errors else None,
        ),
    )
    conn.commit()

    # Only overwrite matches.json when we actually seeded or synced rows (graceful fallback on failed runs)
    if seeded > 0 or upserted > 0 or status == "skipped_no_key":
        export_matches_json(conn, finished)

    health = build_health_report(conn, status, finished)
    HEALTH_OUT.write_text(json.dumps(health, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    conn.close()

    print(json.dumps({"status": status, "seeded": seeded, "upserted": upserted, "changed": changed_total, "requestsUsed": requests_used, "healthy": health["healthy"]}))
    return 0 if status != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
