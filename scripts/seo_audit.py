#!/usr/bin/env python3
"""
Automated Technical SEO Monitor for Fútbol Libre.
Checks every HTML page for:
- Unique title (<= 65 chars) & unique meta description
- Exactly 1 <h1> & zero heading skips
- Exact self-referencing canonical
- Alignment between robots meta and sitemap.xml
- Valid JSON-LD structured data
- Image alt, width, and height attributes
- Outbound target="_blank" rel="nofollow noopener noreferrer"
Writes machine-readable report to data/seo-report.json.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://futbol-libre-live.github.io"
OUT_PATH = ROOT / "data" / "seo-report.json"


def main() -> int:
    issues: list[str] = []
    titles: dict[str, str] = {}
    descs: dict[str, str] = {}
    indexable_urls: set[str] = set()
    schema_types: Counter[str] = Counter()
    pages_report = []

    sm_tree = ET.parse(ROOT / "sitemap.xml")
    s_ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    sitemap_urls = {el.text for el in sm_tree.findall(f".//{s_ns}loc") if el.text}

    for p in sorted(ROOT.rglob("*.html")):
        if ".git" in p.parts:
            continue
        rel = p.relative_to(ROOT).as_posix()
        is_404 = rel == "404.html"
        soup = BeautifulSoup(p.read_text(encoding="utf-8"), "html.parser")

        title = soup.title.string.strip() if soup.title and soup.title.string else ""
        desc_el = soup.find("meta", attrs={"name": "description"})
        desc = desc_el.get("content", "").strip() if desc_el else ""
        robots_el = soup.find("meta", attrs={"name": "robots"})
        robots = robots_el.get("content", "").strip() if robots_el else ""
        canon_el = soup.find("link", rel="canonical")
        canon = canon_el.get("href", "").strip() if canon_el else ""

        expected_url = BASE + ("/" if rel == "index.html" else "/" + rel.replace("index.html", ""))
        if not title:
            issues.append(f"{rel}: missing title")
        elif len(title) > 65:
            issues.append(f"{rel}: title too long ({len(title)} chars)")
        if title in titles:
            issues.append(f"{rel}: duplicate title with {titles[title]}")
        titles[title] = rel

        if not desc:
            issues.append(f"{rel}: missing meta description")
        elif not is_404:
            if desc in descs:
                issues.append(f"{rel}: duplicate meta description with {descs[desc]}")
            descs[desc] = rel

        if not is_404:
            if canon != expected_url:
                issues.append(f"{rel}: canonical mismatch ({canon} != {expected_url})")
            if "noindex" not in robots:
                indexable_urls.add(expected_url)
                if expected_url not in sitemap_urls:
                    issues.append(f"{rel}: indexable URL missing from sitemap.xml")
            elif expected_url in sitemap_urls:
                issues.append(f"{rel}: noindex URL should NOT be in sitemap.xml")

        levels = [int(h.name[1]) for h in soup.find_all(re.compile(r"^h[1-6]$"))]
        if levels.count(1) != 1:
            issues.append(f"{rel}: expected 1 H1, got {levels.count(1)}")
        for i in range(1, len(levels)):
            if levels[i] > levels[i - 1] + 1:
                issues.append(f"{rel}: heading skip h{levels[i-1]} -> h{levels[i]}")

        for s in soup.find_all("script", type="application/ld+json"):
            data = json.loads(s.string or "{}")
            for node in data.get("@graph", [data]):
                if "@type" in node:
                    schema_types[node["@type"]] += 1

        for img in soup.find_all("img"):
            if img.get("alt") is None or not img.get("width") or not img.get("height"):
                issues.append(f"{rel}: img missing alt/width/height ({img.get('src')})")

        for a in soup.find_all("a", target="_blank"):
            if not {"nofollow", "noopener", "noreferrer"}.issubset(set(a.get("rel", []))):
                issues.append(f"{rel}: outbound link missing rel tokens ({a.get('href')})")

        main_el = soup.find("main") or soup.body
        for t in main_el(["script", "style"]):
            t.decompose()
        wc = len(main_el.get_text(" ", strip=True).split())
        pages_report.append({"path": rel, "words": wc, "robots": robots, "titleLength": len(title)})

    for sm_url in sitemap_urls:
        if sm_url not in indexable_urls:
            issues.append(f"sitemap.xml contains non-indexable or missing URL: {sm_url}")

    report = {
        "checkedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "totalPages": len(pages_report),
        "indexablePages": len(indexable_urls),
        "sitemapUrls": len(sitemap_urls),
        "schemaCounts": dict(schema_types),
        "issueCount": len(issues),
        "issues": issues,
        "pages": pages_report,
    }
    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"totalPages": len(pages_report), "indexablePages": len(indexable_urls), "issueCount": len(issues), "schemaCounts": dict(schema_types)}))
    for i in issues:
        print("ISSUE:", i)
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
