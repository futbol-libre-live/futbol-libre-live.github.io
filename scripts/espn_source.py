#!/usr/bin/env python3
"""
Free fixtures source for Fútbol Libre: ESPN's public scoreboard JSON.

- No API key, no account, no cost.
- One request per league per month (``?dates=YYYYMM``), so a full run is ~2 requests per league.
- Results are cached on disk, requests are spaced out and retried with backoff.
- Only match facts are used (teams, kickoff, status, score, venue). No video or stream data.

Used by sync_fixtures.py when FOOTBALL_API_KEY is not set. Can also be run alone to preview:

    python3 scripts/espn_source.py premier-league
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

BASE_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer"
SOURCE_NAME = "ESPN (datos públicos de marcadores)"
SOURCE_URL = "https://www.espn.com/soccer/scoreboard"
CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache" / "espn"
USER_AGENT = "Mozilla/5.0 (compatible; FutbolLibreSync/2.0; +https://futbol-libre-live.github.io/)"

# ESPN status name -> internal status code (same codes the site already understands)
STATUS_MAP = {
    "STATUS_SCHEDULED": "NS",
    "STATUS_TBD": "TBD",
    "STATUS_FIRST_HALF": "1H",
    "STATUS_HALFTIME": "HT",
    "STATUS_SECOND_HALF": "2H",
    "STATUS_IN_PROGRESS": "2H",
    "STATUS_END_OF_REGULATION": "BT",
    "STATUS_OVERTIME": "ET",
    "STATUS_EXTRA_TIME": "ET",
    "STATUS_FIRST_HALF_EXTRA_TIME": "ET",
    "STATUS_SECOND_HALF_EXTRA_TIME": "ET",
    "STATUS_HALFTIME_ET": "BT",
    "STATUS_END_EXTRA_TIME": "BT",
    "STATUS_SHOOTOUT": "P",
    "STATUS_FULL_TIME": "FT",
    "STATUS_FINAL": "FT",
    "STATUS_FINAL_AET": "AET",
    "STATUS_FINAL_PEN": "PEN",
    "STATUS_POSTPONED": "PST",
    "STATUS_DELAYED": "PST",
    "STATUS_CANCELED": "CANC",
    "STATUS_ABANDONED": "ABD",
    "STATUS_SUSPENDED": "SUSP",
    "STATUS_FORFEIT": "AWD",
}
STATE_FALLBACK = {"pre": "NS", "in": "2H", "post": "FT"}


def months_between(start: date, end: date) -> list[str]:
    out, cur = [], date(start.year, start.month, 1)
    while cur <= end:
        out.append(cur.strftime("%Y%m"))
        cur = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
    return out


def fetch_json(url: str, ttl: int, min_delay: float, retries: int) -> tuple[dict[str, Any], bool]:
    """Returns (payload, used_network). Falls back to a stale cached copy if the network fails."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = CACHE_DIR / (hashlib.sha256(url.encode()).hexdigest() + ".json")
    if cache.exists() and time.time() - cache.stat().st_mtime < ttl:
        return json.loads(cache.read_text(encoding="utf-8")), False

    last: Exception | None = None
    for attempt in range(1, retries + 1):
        time.sleep(min_delay * attempt)
        req = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT, "Accept": "application/json", "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
                    raw = gzip.decompress(raw)
                data = json.loads(raw.decode("utf-8"))
            cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            return data, True
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (429, 500, 502, 503, 504):
                break
        except Exception as e:  # network / JSON errors
            last = e
        time.sleep(2 ** attempt)
    if cache.exists():  # stale but real data beats nothing
        return json.loads(cache.read_text(encoding="utf-8")), False
    raise RuntimeError(f"ESPN request failed: {url}: {last}")


def _int(v: Any) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def parse_event(ev: dict[str, Any]) -> dict[str, Any] | None:
    """Turn one ESPN event into a normalized fixture dict. Returns None if data is incomplete."""
    comp = (ev.get("competitions") or [{}])[0]
    teams = comp.get("competitors") or []
    home = next((t for t in teams if t.get("homeAway") == "home"), None)
    away = next((t for t in teams if t.get("homeAway") == "away"), None)
    if not home or not away or not ev.get("date"):
        return None

    st = (ev.get("status") or comp.get("status") or {})
    st_type = st.get("type") or {}
    code = STATUS_MAP.get(st_type.get("name", ""), STATE_FALLBACK.get(st_type.get("state", ""), "NS"))
    started = st_type.get("state") in ("in", "post") and code not in ("PST", "CANC", "TBD")

    kickoff = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(timezone.utc)
    elapsed = None
    if st_type.get("state") == "in":
        m = re.match(r"\s*(\d+)", str(st.get("displayClock") or ""))
        elapsed = int(m.group(1)) if m else None

    week = (ev.get("week") or {}).get("number")
    venue = (comp.get("venue") or ev.get("venue") or {})
    return {
        "providerId": str(ev["id"]),
        "kickoffUtc": kickoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "home": (home.get("team") or {}).get("displayName") or (home.get("team") or {}).get("name"),
        "away": (away.get("team") or {}).get("displayName") or (away.get("team") or {}).get("name"),
        "statusCode": code,
        "elapsed": elapsed,
        # never show a score before the match has started
        "homeScore": _int(home.get("score")) if started else None,
        "awayScore": _int(away.get("score")) if started else None,
        "homePenScore": _int(home.get("shootoutScore")) if code == "PEN" else None,
        "awayPenScore": _int(away.get("shootoutScore")) if code == "PEN" else None,
        "venue": venue.get("fullName") or venue.get("displayName"),
        "round": f"Jornada {week}" if week else None,
    }


def fetch_league(slug: str, date_from: date, date_to: date, *, ttl: int = 600,
                 min_delay: float = 0.6, retries: int = 3) -> tuple[list[dict[str, Any]], int]:
    """All fixtures of one ESPN league between two dates. Returns (fixtures, network_requests)."""
    seen: dict[str, dict[str, Any]] = {}
    used = 0
    for month in months_between(date_from, date_to):
        data, net = fetch_json(f"{BASE_URL}/{slug}/scoreboard?dates={month}&limit=500", ttl, min_delay, retries)
        used += int(net)
        for ev in data.get("events") or []:
            fx = parse_event(ev)
            if not fx or not fx["home"] or not fx["away"]:
                continue
            day = datetime.fromisoformat(fx["kickoffUtc"].replace("Z", "+00:00")).date()
            if date_from <= day <= date_to:
                seen[fx["providerId"]] = fx
    return sorted(seen.values(), key=lambda f: f["kickoffUtc"]), used


def iter_window(days_back: int = 3, days_ahead: int = 10) -> tuple[date, date]:
    today = datetime.now(timezone.utc).date()
    return today - timedelta(days=days_back), today + timedelta(days=days_ahead)


if __name__ == "__main__":
    cfg = json.loads((Path(__file__).resolve().parent.parent / "data" / "competitions.json").read_text(encoding="utf-8"))
    wanted = set(sys.argv[1:])
    d0, d1 = iter_window()
    for c in cfg["competitions"]:
        if (wanted and c["id"] not in wanted) or not c.get("espnSlug"):
            continue
        fixtures, used = fetch_league(c["espnSlug"], d0, d1)
        print(f"== {c['name']} ({c['espnSlug']}): {len(fixtures)} fixtures, {used} requests")
        for f in fixtures:
            score = f"{f['homeScore']}-{f['awayScore']}" if f["homeScore"] is not None else "vs"
            print(f"  {f['kickoffUtc']}  {f['home']} {score} {f['away']}  [{f['statusCode']}]")
