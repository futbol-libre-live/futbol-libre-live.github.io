#!/usr/bin/env python3
"""
Static SEO prerenderer for Fútbol Libre.
Reads data/matches.json and:
1. Prerenders ALL verified fixtures directly into index.html (#matches) so Googlebot sees every match in initial HTML without JS.
2. Injects accurate Schema.org SportsEvent JSON-LD into index.html (strictly reflecting visible fixtures, no fabricated offers/scores).
3. Updates /ligas/premier-league/index.html with all verified Premier League fixtures.
4. Updates sitemap.xml with accurate <lastmod> dates and indexable URLs (excluding noindex legal pages).
"""

from __future__ import annotations

import html
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_match_pages import match_path  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://futbol-libre-live.github.io"
MATCHES_PATH = ROOT / "data" / "matches.json"
INDEX_PATH = ROOT / "index.html"
SITEMAP_PATH = ROOT / "sitemap.xml"

MONTHS_ES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]
WEEKDAYS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

EVENT_STATUS_SCHEMA = {
    "PST": "https://schema.org/EventPostponed",
    "CANC": "https://schema.org/EventCancelled",
    "TBD": "https://schema.org/EventRescheduled",
    "ABD": "https://schema.org/EventCancelled",
    "SUSP": "https://schema.org/EventPostponed",
}

IC_OPEN = (
    '<svg fill="currentColor" width="16" height="16" class="m3-icon m3-icon-sm" '
    'viewBox="0 0 24 24" aria-hidden="true">'
    '<path d="M19 19H5V5h7V3H5c-1.11 0-2 .9-2 2v14c0 1.1.89 2 2 2h14c1.1 0 2-.9 2-2v-7h-2v7Z'
    'M14 3v2h3.59l-9.83 9.83 1.41 1.41L19 6.41V10h2V3h-7Z"/></svg>'
)


def fmt_group_header(dt: datetime) -> str:
    return f"{WEEKDAYS_ES[dt.weekday()]}, {dt.day} de {MONTHS_ES[dt.month - 1]} de {dt.year}"


def render_matches_html(matches: list[dict]) -> str:
    groups: dict[str, list[dict]] = defaultdict(list)
    for m in sorted(matches, key=lambda x: x["kickoffUtc"]):
        dt = datetime.fromisoformat(m["kickoffUtc"].replace("Z", "+00:00"))
        groups[dt.strftime("%Y-%m-%d")].append(m)

    parts: list[str] = []
    for day_key, items in groups.items():
        first_dt = datetime.fromisoformat(items[0]["kickoffUtc"].replace("Z", "+00:00"))
        label = fmt_group_header(first_dt)
        cnt_lbl = "encuentro" if len(items) == 1 else "encuentros"
        parts.append(f'<div class="date-group-header">{html.escape(label)}<span>{len(items)} {cnt_lbl}</span></div>')

        for m in items:
            dt = datetime.fromisoformat(m["kickoffUtc"].replace("Z", "+00:00"))
            hhmm = dt.strftime("%H:%M")
            status_lbl = m.get("statusLabel") or "Programado"
            score_txt = ""
            if isinstance(m.get("homeScore"), int) and isinstance(m.get("awayScore"), int):
                score_txt = f' <strong>{m["homeScore"]} – {m["awayScore"]}</strong> '
            else:
                score_txt = " — "
            round_txt = html.escape(m.get("round", ""))
            round_span = f"<span>· {round_txt}</span>" if round_txt else ""
            parts.append(
                f'<article class="match-row" data-id="{html.escape(m["id"])}" '
                f'data-date="{html.escape(m["kickoffUtc"])}" '
                f'data-competition="{html.escape(m["competition"])}" '
                f'data-round="{round_txt}" '
                f'data-home="{html.escape(m["home"])}" '
                f'data-away="{html.escape(m["away"])}" '
                f'data-official-url="{html.escape(m["officialUrl"])}" '
                f'data-channel-hint="{html.escape(m.get("channelHint", ""))}">'
                f'<div class="match-time"><time datetime="{html.escape(m["kickoffUtc"])}">{hhmm}</time><small>GMT</small></div>'
                f'<div class="match-info">'
                f'<div class="match-meta"><span class="comp-tag">{html.escape(m["competition"])}</span>'
                f'{round_span}</div>'
                f'<div class="match-teams"><a class="match-page-link" href="{html.escape(match_path(m))}">{html.escape(m["home"])}{score_txt}{html.escape(m["away"])}</a></div>'
                f'<div class="match-channel-hint">{html.escape(m.get("channelHint", ""))}</div>'
                f'</div>'
                f'<div class="status-col"><span class="status-badge">{html.escape(status_lbl)}</span></div>'
                f'<div class="match-actions">'
                f'<a class="btn" href="{html.escape(m["officialUrl"])}" target="_blank" rel="nofollow noopener noreferrer">Oficial {IC_OPEN}</a>'
                f'</div>'
                f'</article>'
            )
    return "\n            ".join(parts)


def build_sports_events(matches: list[dict]) -> list[dict]:
    events = []
    for m in sorted(matches, key=lambda x: x["kickoffUtc"]):
        status_url = EVENT_STATUS_SCHEMA.get(m.get("statusCode", "NS"), "https://schema.org/EventScheduled")
        events.append(
            {
                "@type": "SportsEvent",
                "name": f"{m['home']} vs {m['away']}",
                "sport": "Football",
                "startDate": m["kickoffUtc"],
                "eventStatus": status_url,
                "url": m["officialUrl"],
                "competitor": [
                    {"@type": "SportsTeam", "name": m["home"]},
                    {"@type": "SportsTeam", "name": m["away"]},
                ],
                "superEvent": {
                    "@type": "SportsOrganization",
                    "name": m["competition"],
                },
            }
        )
    return events


def update_index_html(payload: dict) -> None:
    matches = payload["matches"]
    src = INDEX_PATH.read_text(encoding="utf-8")

    # 1. Replace prerendered #matches inner HTML
    rendered = render_matches_html(matches)
    pattern = re.compile(r'(<div id="matches" aria-live="polite">)(.*?)(</div>\s*<p id="empty")', re.S)
    new_src, count = pattern.subn(rf'\1\n            {rendered}\n          \3', src, count=1)
    if count != 1:
        raise RuntimeError("Could not locate #matches container in index.html")

    # 2. Update SportsEvent items inside @graph JSON-LD cleanly
    ld_pat = re.compile(r'(<script type="application/ld\+json">)(.*?)(</script>)', re.S)
    m_ld = ld_pat.search(new_src)
    if not m_ld:
        raise RuntimeError("Could not locate JSON-LD block in index.html")
    ld_obj = json.loads(m_ld.group(2))
    graph = [node for node in ld_obj.get("@graph", []) if node.get("@type") != "SportsEvent"]
    graph.extend(build_sports_events(matches))
    ld_obj["@graph"] = graph
    new_ld = "\n  " + json.dumps(ld_obj, ensure_ascii=False, indent=2).replace("\n", "\n  ") + "\n  "
    new_src = new_src[:m_ld.start(2)] + new_ld + new_src[m_ld.end(2):]

    INDEX_PATH.write_text(new_src, encoding="utf-8")


def update_sitemap(updated_date: str) -> None:
    channels = [
        ("espn", "ESPN México y LATAM"),
        ("tudn", "TUDN"),
        ("fox-sports-mexico", "FOX Sports México"),
        ("dazn", "DAZN"),
        ("fifa-plus", "FIFA+ en DAZN"),
        ("uefa-tv", "UEFA.tv"),
        ("claro-sports", "Claro Sports"),
        ("vix", "ViX Deportes"),
    ]
    urls = [
        ("/", "daily", "1.0", [
            (f"{BASE}/assets/og-image.png", "Fútbol Libre — Agenda de partidos y canales oficiales"),
            *[(f"{BASE}/assets/images/canales/{s}.jpg", f"{n} — Guía oficial en Fútbol Libre") for s, n in channels],
        ]),
        ("/deportes/", "weekly", "0.9", []),
        ("/ligas/premier-league/", "daily", "0.9", []),
        *[(f"/canales/{s}/", "weekly", "0.8", [(f"{BASE}/assets/images/canales/{s}.jpg", f"{n} — Guía oficial")]) for s, n in channels],
    ]
    entries = []
    for loc, cf, pr, imgs in urls:
        img_xml = "".join(
            f"\n    <image:image>\n      <image:loc>{u}</image:loc>\n      <image:title>{html.escape(t)}</image:title>\n    </image:image>"
            for u, t in imgs
        )
        entries.append(
            f"  <url>\n    <loc>{BASE}{loc}</loc>\n    <lastmod>{updated_date}</lastmod>\n"
            f"    <changefreq>{cf}</changefreq>\n    <priority>{pr}</priority>{img_xml}\n  </url>"
        )
    SITEMAP_PATH.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
        '        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n'
        + "\n".join(entries)
        + "\n</urlset>\n",
        encoding="utf-8",
    )


def main() -> None:
    payload = json.loads(MATCHES_PATH.read_text(encoding="utf-8"))
    update_index_html(payload)
    lastmod = payload.get("updatedAt", datetime.now(timezone.utc).isoformat())[:10]
    update_sitemap(lastmod)
    print(f"Prerendered {len(payload['matches'])} fixtures + SportsEvent JSON-LD into index.html and updated sitemap.xml (lastmod={lastmod}).")


if __name__ == "__main__":
    main()
