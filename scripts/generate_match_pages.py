#!/usr/bin/env python3
"""
Match page generator for Fútbol Libre.

Reads the verified fixtures in data/matches.json (written by sync_fixtures.py from
API-Football) and builds one static, indexable SEO page per match:

    /partido/<home>-vs-<away>-<yyyy-mm-dd>/index.html

Each page has: kickoff time in the main Spanish-speaking time zones, status / score,
where to watch (official broadcasters only, with links to their official sites),
other matches of the same day, FAQ, and SportsEvent + BreadcrumbList + FAQPage JSON-LD.

It also builds the hub page /partidos/ and adds every match page to sitemap.xml.
Pages of matches that leave the API window are kept (they keep ranking) and are
remembered in data/match-pages.json.

No stream links are scraped, embedded or generated: watch links go only to official sites.

Usage:
    python3 scripts/generate_match_pages.py            # build pages + sitemap
    python3 scripts/generate_match_pages.py --dry-run  # only print what would be built
"""

from __future__ import annotations

import argparse
import html
import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://futbol-libre-live.github.io"
MATCHES_PATH = ROOT / "data" / "matches.json"
COMPETITIONS_PATH = ROOT / "data" / "competitions.json"
MANIFEST_PATH = ROOT / "data" / "match-pages.json"
SITEMAP_PATH = ROOT / "sitemap.xml"
TEMPLATE_PATH = ROOT / "ligas" / "premier-league" / "index.html"
PAGES_DIR = ROOT / "partido"
HUB_DIR = ROOT / "partidos"

MONTHS_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
             "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
WEEKDAYS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

# Countries people search from most for "<equipo> vs <equipo> en vivo".
TIME_ZONES = [
    ("México (CDMX)", "America/Mexico_City"),
    ("Colombia / Perú / Ecuador", "America/Bogota"),
    ("Argentina / Uruguay", "America/Argentina/Buenos_Aires"),
    ("Chile", "America/Santiago"),
    ("Venezuela / Bolivia", "America/Caracas"),
    ("Estados Unidos (ET)", "America/New_York"),
    ("España", "Europe/Madrid"),
]

STATUS_SCHEMA = {
    "PST": "https://schema.org/EventPostponed",
    "SUSP": "https://schema.org/EventPostponed",
    "CANC": "https://schema.org/EventCancelled",
    "ABD": "https://schema.org/EventCancelled",
    "TBD": "https://schema.org/EventRescheduled",
}
LIVE = {"1H", "HT", "2H", "ET", "BT", "P", "INT"}
FINISHED = {"FT", "AET", "PEN", "AWD", "WO"}

EXT = 'target="_blank" rel="nofollow noopener noreferrer"'

# Internal channel guides that already exist on the site.
CHANNEL_PAGES = {
    "espn": "/canales/espn/",
    "disney": "/canales/espn/",
    "tudn": "/canales/tudn/",
    "fox sports": "/canales/fox-sports-mexico/",
    "dazn": "/canales/dazn/",
    "fifa+": "/canales/fifa-plus/",
    "uefa.tv": "/canales/uefa-tv/",
    "claro sports": "/canales/claro-sports/",
    "vix": "/canales/vix/",
}


# ---------------------------------------------------------------- helpers

def esc(s: object) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def slugify(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    t = t.replace("&", " y ")
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return re.sub(r"-{2,}", "-", t)


def parse_utc(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc)


def match_slug(m: dict) -> str:
    return f"{slugify(m['home'])}-vs-{slugify(m['away'])}-{parse_utc(m['kickoffUtc']).strftime('%Y-%m-%d')}"


def match_path(m: dict) -> str:
    return f"/partido/{match_slug(m)}/"


def long_date(dt: datetime) -> str:
    return f"{WEEKDAYS_ES[dt.weekday()]} {dt.day} de {MONTHS_ES[dt.month - 1]} de {dt.year}"


def short_date(dt: datetime) -> str:
    return f"{dt.day} de {MONTHS_ES[dt.month - 1]}"


def fit_title(candidates: list[str], limit: int = 65) -> str:
    for c in candidates:
        if len(c) <= limit:
            return c
    return candidates[-1][: limit - 1].rstrip() + "…"


def has_score(m: dict) -> bool:
    return isinstance(m.get("homeScore"), int) and isinstance(m.get("awayScore"), int)


def channel_links(hint: str) -> str:
    """Escape the broadcaster hint and link names that have an internal guide page."""
    out = esc(hint)
    for key, href in CHANNEL_PAGES.items():
        pat = re.compile(rf"(?<![\w/>])({re.escape(esc(key))}(?:\s?\d)?)", re.I)
        if pat.search(out):
            out = pat.sub(lambda mm: f'<a href="{href}">{mm.group(1)}</a>', out, count=1)
    return out


# ---------------------------------------------------------------- template

class Template:
    """Re-uses the site's real header, nav, footer and stylesheet from an existing page."""

    def __init__(self, path: Path) -> None:
        src = path.read_text(encoding="utf-8")
        body_start = src.index('<body id="top">')
        main_open = '<main id="contenido">'
        main_start = src.index(main_open)
        main_end = src.index("</main>")
        self.chrome_top = src[body_start:main_start + len(main_open)]
        self.chrome_bottom = src[main_end:]
        css = re.search(r'<link rel="stylesheet" href="/assets/css/styles\.css[^"]*">', src)
        self.css_link = css.group(0) if css else '<link rel="stylesheet" href="/assets/css/styles.css">'

    def page(self, *, url: str, title: str, desc: str, ld: dict, body: str, og_type: str = "website") -> str:
        ld_json = json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")
        return f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1">
  <link rel="canonical" href="{esc(url)}">
  <meta name="description" content="{esc(desc)}">
  <meta property="og:type" content="{og_type}">
  <meta property="og:site_name" content="Fútbol Libre">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(desc)}">
  <meta property="og:url" content="{esc(url)}">
  <meta property="og:image" content="{BASE}/assets/og-image.png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:locale" content="es_MX">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{esc(title)}">
  <meta name="twitter:description" content="{esc(desc)}">
  <meta name="twitter:image" content="{BASE}/assets/og-image.png">
  <meta name="referrer" content="strict-origin-when-cross-origin">
  <meta name="theme-color" content="#0c0f10">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Poppins:wght@600;700;800&display=swap" rel="stylesheet">
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <link rel="icon" type="image/png" sizes="192x192" href="/assets/icon-192.png">
  <link rel="apple-touch-icon" sizes="180x180" href="/assets/apple-touch-icon.png">
  {self.css_link}
  <script type="application/ld+json">{ld_json}</script>
</head>
{self.chrome_top}
{body}
  {self.chrome_bottom}"""


# ---------------------------------------------------------------- match page

TABLE = 'style="width:100%;border-collapse:collapse"'
TH = 'style="text-align:left;padding:10px 14px;border-bottom:1px solid var(--line-soft)"'
TD = 'style="padding:10px 14px;border-bottom:1px solid var(--line-soft);color:var(--ink-secondary)"'
HEAD_TH = 'style="text-align:left;padding:10px 14px;font-size:14px;color:var(--green-dark)"'


MATCH_WINDOW_MIN = 115  # same window as getMatchStatus() in assets/js/app.js


def status_text(m: dict, now: datetime | None = None) -> str:
    """Provider status first; if the API has none (NS), estimate from the clock like the homepage does."""
    code = m.get("statusCode") or "NS"
    label = m.get("statusLabel") or "Programado"
    if code in LIVE and m.get("elapsed"):
        return f"{label} · {m['elapsed']}'"
    if code != "NS":
        return label
    now = now or datetime.now(timezone.utc)
    mins = (now - parse_utc(m["kickoffUtc"])).total_seconds() / 60
    if 0 <= mins <= MATCH_WINDOW_MIN:
        return "En horario"
    if mins > MATCH_WINDOW_MIN:
        return "Finalizado"
    return label


def score_text(m: dict) -> str:
    if not has_score(m):
        return "vs"
    s = f"{m['homeScore']} – {m['awayScore']}"
    if isinstance(m.get("homePenScore"), int) and isinstance(m.get("awayPenScore"), int):
        s += f" (pen. {m['homePenScore']}–{m['awayPenScore']})"
    return s


def build_match_page(tpl: Template, m: dict, comp: dict, same_day: list[dict]) -> tuple[str, str, str]:
    dt = parse_utc(m["kickoffUtc"])
    home, away, league = m["home"], m["away"], m["competition"]
    path = match_path(m)
    url = BASE + path
    code = m.get("statusCode") or "NS"
    hint = m.get("channelHint") or comp.get("defaultChannel") or "Consulta el operador oficial de tu país"
    official = m.get("officialUrl") or comp.get("officialUrl") or ""
    when = short_date(dt)

    if code in FINISHED and has_score(m):
        title = fit_title([
            f"{home} {m['homeScore']}-{m['awayScore']} {away}: resultado | {league}",
            f"{home} {m['homeScore']}-{m['awayScore']} {away}: resultado",
            f"{home} vs {away}: resultado",
        ])
        desc = (f"Resultado de {home} vs {away} ({league}, {when}): {m['homeScore']}-{m['awayScore']}. "
                f"Ficha del partido, horario y canales oficiales.")
    else:
        title = fit_title([
            f"{home} vs {away} en vivo: hora y canal | Fútbol Libre",
            f"{home} vs {away} en vivo: hora y canal",
            f"{home} vs {away}: horario y canal",
            f"{home} vs {away}",
        ])
        desc = (f"¿A qué hora juega {home} vs {away}? {league} {m.get('round') or ''}, {long_date(dt)}. "
                f"Horario en México, Argentina, Colombia y España y dónde verlo en canales oficiales.").replace("  ", " ")

    # Kickoff in each country
    tz_rows = []
    for country, tz in TIME_ZONES:
        local = dt.astimezone(ZoneInfo(tz))
        day_note = "" if local.date() == dt.date() else f" ({short_date(local)})"
        tz_rows.append(f'<tr><th scope="row" {TH}>{esc(country)}</th><td {TD}>{local.strftime("%H:%M")} h{esc(day_note)}</td></tr>')
    tz_rows.insert(0, f'<tr><th scope="row" {TH}>GMT / UTC</th><td {TD}>{dt.strftime("%H:%M")} h</td></tr>')

    # Other matches the same day
    others = [o for o in same_day if o["id"] != m["id"]][:8]
    others_html = "".join(
        f'<li><a href="{esc(match_path(o))}">{esc(o["home"])} vs {esc(o["away"])}</a> '
        f'<span>· {esc(o["competition"])} · {parse_utc(o["kickoffUtc"]).strftime("%H:%M")} GMT</span></li>'
        for o in others
    )

    mx = dt.astimezone(ZoneInfo("America/Mexico_City")).strftime("%H:%M")
    ar = dt.astimezone(ZoneInfo("America/Argentina/Buenos_Aires")).strftime("%H:%M")
    es = dt.astimezone(ZoneInfo("Europe/Madrid")).strftime("%H:%M")
    faq = [
        (f"¿A qué hora juega {home} vs {away}?",
         f"El partido está programado para el {long_date(dt)} a las {dt.strftime('%H:%M')} GMT: "
         f"{mx} h en México, {ar} h en Argentina y {es} h en España."),
        (f"¿Dónde ver {home} vs {away} en vivo?",
         f"Según los derechos habituales de {league}: {hint}. Confirma siempre en la guía del operador oficial de tu país."),
        (f"¿Qué competición es {home} vs {away}?",
         f"Es un partido de {league}{(' (' + m['round'] + ')') if m.get('round') else ''}."),
    ]
    faq_html = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in faq)

    venue = f" · {esc(m['venue'])}" if m.get("venue") else ""
    official_btn = (f'<a class="btn" href="{esc(official)}" {EXT}>Ficha oficial</a>' if official.startswith("https://") else "")
    source = esc(m.get("sourceName") or "API-Football v3")

    body = f"""
    <section class="masthead">
      <div class="wrap masthead-inner">
        <div>
          <nav class="breadcrumbs" aria-label="Ruta de navegación"><a href="/">Inicio</a><span aria-hidden="true">/</span><a href="/partidos/">Partidos</a><span aria-hidden="true">/</span><span aria-current="page">{esc(home)} vs {esc(away)}</span></nav>
          <p class="eyebrow">{esc(league)}{(' · ' + esc(m['round'])) if m.get('round') else ''}{venue}</p>
          <h1>{esc(home)} {esc(score_text(m))} {esc(away)}</h1>
          <p class="masthead-lead"><time datetime="{esc(m['kickoffUtc'])}">{esc(long_date(dt))}, {dt.strftime('%H:%M')} GMT</time> · <strong>{esc(status_text(m))}</strong></p>
        </div>
        {official_btn}
      </div>
    </section>
    <div class="wrap portal">
      <section class="section" aria-labelledby="horario">
        <div class="section-head"><div><h2 id="horario">Horario de {esc(home)} vs {esc(away)} por país</h2>
          <p>Hora oficial de inicio convertida a cada zona horaria.</p></div>
          <a class="pill" href="/#agenda">Ver en tu hora local</a></div>
        <div class="panel" style="overflow-x:auto">
          <table {TABLE}>
            <thead><tr style="background:var(--surface-alt);border-bottom:1px solid var(--line)"><th scope="col" {HEAD_TH}>País</th><th scope="col" {HEAD_TH}>Hora de inicio</th></tr></thead>
            <tbody>{''.join(tz_rows)}</tbody>
          </table>
        </div>
      </section>
      <section class="section" aria-labelledby="donde-ver">
        <div class="section-head"><div><h2 id="donde-ver">Dónde ver {esc(home)} vs {esc(away)}</h2>
          <p>Solo canales y plataformas con derechos oficiales. Fútbol Libre no aloja ni retransmite video.</p></div></div>
        <div class="panel" style="padding:16px 18px">
          <p>{channel_links(hint)}</p>
          <p>Los derechos cambian por país y temporada: revisa la guía de tu operador antes del partido.</p>
        </div>
      </section>
      {f'''<section class="section" aria-labelledby="mas-partidos">
        <div class="section-head"><div><h2 id="mas-partidos">Más partidos del {esc(short_date(dt))}</h2></div><a class="pill" href="/partidos/">Todos los partidos</a></div>
        <div class="panel"><ul class="match-links">{others_html}</ul></div>
      </section>''' if others_html else ''}
      <section class="section" aria-labelledby="faq">
        <div class="section-head"><div><h2 id="faq">Preguntas frecuentes</h2></div></div>
        <div class="panel faq-list">{faq_html}</div>
      </section>
      <p class="schedule-source">Fuente de datos: {source}. Actualizado automáticamente; los horarios pueden cambiar por televisión.</p>
    </div>
  """

    event: dict = {
        "@type": "SportsEvent",
        "@id": url + "#evento",
        "name": f"{home} vs {away}",
        "url": url,
        "sport": "Football",
        "startDate": m["kickoffUtc"],
        "eventStatus": STATUS_SCHEMA.get(code, "https://schema.org/EventScheduled"),
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "homeTeam": {"@type": "SportsTeam", "name": home},
        "awayTeam": {"@type": "SportsTeam", "name": away},
        "competitor": [{"@type": "SportsTeam", "name": home}, {"@type": "SportsTeam", "name": away}],
        "superEvent": {"@type": "SportsEvent", "name": league},
        "image": f"{BASE}/assets/og-image.png",
        "description": desc,
    }
    if m.get("venue"):
        event["location"] = {"@type": "Place", "name": m["venue"]}
    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Inicio", "item": BASE + "/"},
                {"@type": "ListItem", "position": 2, "name": "Partidos", "item": BASE + "/partidos/"},
                {"@type": "ListItem", "position": 3, "name": f"{home} vs {away}", "item": url},
            ]},
            event,
            {"@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq
            ]},
        ],
    }
    return path, tpl.page(url=url, title=title, desc=desc, ld=ld, body=body), title


# ---------------------------------------------------------------- hub page

def build_hub(tpl: Template, entries: list[dict]) -> str:
    url = BASE + "/partidos/"
    now = datetime.now(timezone.utc)
    upcoming = sorted([e for e in entries if parse_utc(e["kickoffUtc"]) >= now], key=lambda e: e["kickoffUtc"])
    past = sorted([e for e in entries if parse_utc(e["kickoffUtc"]) < now], key=lambda e: e["kickoffUtc"], reverse=True)[:200]

    def block(items: list[dict]) -> str:
        groups: dict[str, list[dict]] = defaultdict(list)
        for e in items:
            groups[long_date(parse_utc(e["kickoffUtc"]))].append(e)
        out = []
        for day, rows in groups.items():
            lis = "".join(
                f'<li><a href="{esc(e["path"])}">{esc(e["home"])} vs {esc(e["away"])}</a> '
                f'<span>· {esc(e["competition"])} · {parse_utc(e["kickoffUtc"]).strftime("%H:%M")} GMT</span></li>'
                for e in rows)
            out.append(f'<div class="date-group-header">{esc(day)}<span>{len(rows)}</span></div><ul class="match-links">{lis}</ul>')
        return "".join(out) or '<p style="padding:16px 18px">Sin partidos por ahora.</p>'

    title = "Partidos de hoy y próximos: horarios y canales | Fútbol Libre"
    desc = "Todos los partidos de fútbol de hoy y de los próximos días con horario por país y dónde verlos en canales oficiales."
    body = f"""
    <section class="masthead">
      <div class="wrap masthead-inner"><div>
        <nav class="breadcrumbs" aria-label="Ruta de navegación"><a href="/">Inicio</a><span aria-hidden="true">/</span><span aria-current="page">Partidos</span></nav>
        <p class="eyebrow">Agenda actualizada automáticamente</p>
        <h1>Partidos de fútbol: horarios y dónde verlos</h1>
        <p class="masthead-lead">{len(upcoming)} partidos próximos · ficha individual con horario por país y canales oficiales.</p>
      </div></div>
    </section>
    <div class="wrap portal">
      <section class="section" aria-labelledby="proximos">
        <div class="section-head"><div><h2 id="proximos">Próximos partidos</h2></div></div>
        <div class="panel">{block(upcoming)}</div>
      </section>
      <section class="section" aria-labelledby="resultados">
        <div class="section-head"><div><h2 id="resultados">Partidos recientes</h2></div></div>
        <div class="panel">{block(past)}</div>
      </section>
    </div>
  """
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Inicio", "item": BASE + "/"},
            {"@type": "ListItem", "position": 2, "name": "Partidos", "item": url}]},
        {"@type": "CollectionPage", "url": url, "name": title, "description": desc, "inLanguage": "es"},
    ]}
    return tpl.page(url=url, title=title, desc=desc, ld=ld, body=body)


# ---------------------------------------------------------------- sitemap

def update_sitemap(entries: list[dict], lastmod: str) -> int:
    src = SITEMAP_PATH.read_text(encoding="utf-8")
    # drop previous generated entries so the run is idempotent
    src = re.sub(r"\s*<url>\s*<loc>[^<]*/partidos?/[^<]*</loc>.*?</url>", "", src, flags=re.S)
    now = datetime.now(timezone.utc)
    new = [f"  <url>\n    <loc>{BASE}/partidos/</loc>\n    <lastmod>{lastmod}</lastmod>\n"
           f"    <changefreq>hourly</changefreq>\n    <priority>0.9</priority>\n  </url>"]
    for e in sorted(entries, key=lambda e: e["kickoffUtc"], reverse=True):
        recent = abs((parse_utc(e["kickoffUtc"]) - now).days) <= 3
        new.append(f"  <url>\n    <loc>{BASE}{esc(e['path'])}</loc>\n    <lastmod>{e['updated'][:10]}</lastmod>\n"
                   f"    <changefreq>{'hourly' if recent else 'weekly'}</changefreq>\n"
                   f"    <priority>{'0.8' if recent else '0.5'}</priority>\n  </url>")
    src = src.replace("</urlset>", "\n".join(new) + "\n</urlset>")
    SITEMAP_PATH.write_text(src, encoding="utf-8")
    return len(new)


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="print the pages without writing files")
    args = ap.parse_args()

    payload = json.loads(MATCHES_PATH.read_text(encoding="utf-8"))
    matches = [m for m in payload.get("matches", []) if m.get("home") and m.get("away") and m.get("kickoffUtc")]
    comps = {c["id"]: c for c in json.loads(COMPETITIONS_PATH.read_text(encoding="utf-8")).get("competitions", [])}
    manifest: dict = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else {}
    tpl = Template(TEMPLATE_PATH)
    stamp = payload.get("updatedAt") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    by_day: dict[str, list[dict]] = defaultdict(list)
    for m in matches:
        by_day[parse_utc(m["kickoffUtc"]).strftime("%Y-%m-%d")].append(m)
    for day in by_day.values():
        day.sort(key=lambda x: x["kickoffUtc"])

    built = changed = 0
    for m in matches:
        day = parse_utc(m["kickoffUtc"]).strftime("%Y-%m-%d")
        path, page, title = build_match_page(tpl, m, comps.get(m.get("competitionId"), {}), by_day[day])
        out = ROOT / path.strip("/") / "index.html"
        built += 1
        old = out.read_text(encoding="utf-8") if out.exists() else None
        if args.dry_run:
            print(f"[dry-run] {path}  ->  {title}")
            continue
        if old != page:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(page, encoding="utf-8")
            changed += 1
            manifest[m["id"]] = {"path": path, "home": m["home"], "away": m["away"],
                                 "competition": m["competition"], "kickoffUtc": m["kickoffUtc"], "updated": stamp}
        else:
            manifest.setdefault(m["id"], {"path": path, "home": m["home"], "away": m["away"],
                                          "competition": m["competition"], "kickoffUtc": m["kickoffUtc"], "updated": stamp})

    if args.dry_run:
        print(f"[dry-run] {built} match pages would be built.")
        return 0

    for m in payload.get("matches", []):
        if m in matches:
            m["pagePath"] = match_path(m)
    MATCHES_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # forget pages whose file was deleted by hand
    manifest = {k: v for k, v in manifest.items() if (ROOT / v["path"].strip("/") / "index.html").exists()}
    # one entry per page URL: a match can change id when its data source changes
    current_ids = {m["id"] for m in matches}
    by_path: dict[str, str] = {}
    for k in sorted(manifest, key=lambda k: (k in current_ids, manifest[k]["updated"])):
        by_path[manifest[k]["path"]] = k
    manifest = {k: manifest[k] for k in by_path.values()}
    entries = list(manifest.values())

    HUB_DIR.mkdir(exist_ok=True)
    (HUB_DIR / "index.html").write_text(build_hub(tpl, entries), encoding="utf-8")
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    n = update_sitemap(entries, stamp[:10])
    print(f"Match pages: {built} built, {changed} changed, {len(entries)} total kept. Sitemap: +{n} URLs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
