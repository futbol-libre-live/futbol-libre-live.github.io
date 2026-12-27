# Production Release Report — Fútbol Libre

**Live URL:** `https://futbol-libre-live.github.io/`
**Release Date:** 2026-12-27
**GitHub Pages Status:** `built` (latest tested deployment: `595a21cbc9d10c230744ccf6eb0ecf5e7ece40b9`)

> All metrics below are **measured** results from executed commands and CI workflows. Tools not available in this environment (`lighthouse` CLI, real-user CrUX/RUM) are explicitly marked **Not measured here**.

---

## 1. Automated Test Report

| Test Suite | Command / Workflow | Result |
|---|---|---|
| Technical SEO Audit (18 HTML pages, JSON-LD, canonicals, sitemap) | `python3 scripts/seo_audit.py` | **PASS** — 18 pages, 11 indexable, `issueCount: 0` |
| Broken-Link Audit (internal routes + `#` / `/#` anchors) | Python BeautifulSoup link check | **PASS** — `752` internal links/anchors checked, `0` broken |
| SQLite Online Backup & Restore Verification | `python3 scripts/backup_and_verify.py` | **PASS** — `65536 B`, `integrity_check: ok`, `13/13` fixtures restored |
| Status Normalization & Failure-Mode Tests | In-memory SQLite unit tests | **PASS** — `None`/`""`/unknown → `NS`, `PST`/`AET`/`PEN`/`ABD`/`CANC`, non-existent override safe no-op |
| Static Security Hygiene + Live Uptime CI | GitHub Actions `Security Scan, Backup Test & Uptime Check` | **SUCCESS** (`2026-12-27T12:27:20Z`) |
| Schedule & Data File Validator CI | GitHub Actions `Validate Schedule & Data Files` | **SUCCESS** (`2026-12-27T12:24:17Z`) |
| Dependency Security Monitoring | GitHub Actions `Dependabot Updates` | **SUCCESS** (`2026-12-27T12:27:25Z`) |
| Browser Visual QA (desktop `1280×800`, tablet `768×1024`, mobile `390×844`) | Prior Playwright/browser subagent run | **PASS** — 0 console errors, 0 horizontal overflow |

---

## 2. Live Performance & Concurrent Load Test

- **Homepage compressed transfer size:** `10,948 B` (~10.7 KB gzip/br)
- **Test parameters:** `30` requests, `concurrency=10`, `curl --compressed` against `https://futbol-libre-live.github.io/`
- **Success rate:** `30/30` HTTP `200` (0 errors)
- **TTFB (ms):** min `429.8` · p50 `465.2` · max `569.6`
- **Total transfer time (ms):** min `558.3` · p50 `599.6` · max `718.7`
- **Lighthouse CLI / Core Web Vitals (LCP, INP, CLS lab & CrUX):** **Not measured here** (`lighthouse` CLI is not installed in this environment). Run PageSpeed Insights (`https://pagespeed.web.dev/`) for official lab/field CWV scores.

---

## 3. Data Synchronization & API Report

- **Database:** `data/football.db` (SQLite, 13 seeded verified fixtures, 8 configured competitions).
- **Health report (`data/health.json`):** `healthy: true`, `duplicateGroups: []`, `missingRequiredFields: []`.
- **Live sync secret:** `FOOTBALL_API_KEY` is **not yet set** in GitHub Actions Secrets, so `sync-fixtures.yml` safely runs in `skipped_no_key` fallback mode without fabricating scores or corrupting `data/matches.json`.

---

## 4. Broken-Link & External URL Report

- **Internal links/anchors:** `752` checked, **`0` broken**.
- **External URLs:** `17` unique official URLs referenced (all with `rel="nofollow noopener noreferrer"`). Prior check returned HTTP `200` on 7/8 official channel sites; `https://www.foxsports.com.mx/` is confirmed as the official domain via search though unreachable via this local network's DNS.

---

## 5. Security Report

See [`docs/SECURITY-RELIABILITY-AUDIT.md`](SECURITY-RELIABILITY-AUDIT.md) and [`SECURITY.md`](../SECURITY.md). Zero hardcoded secrets, zero unsafe JS/Python sinks, zero inline event handlers, zero cookies/trackers.

---

## 6. Deployment & Rollback Runbook

- **Production deploy:** Push to `main` → GitHub Pages builds automatically (`pages-build-deployment`).
- **Rollback:**
  ```bash
  git revert <bad-commit-sha>
  git push origin main
  ```
- **Manual DB restore:** Copy latest verified backup from `.cache/backups/football-*.db` to `data/football.db`, run `python3 scripts/sync_fixtures.py && python3 scripts/prerender_seo.py && python3 scripts/seo_audit.py`, then commit and push.

---

## 7. Unresolved / Manual Owner Actions

1. Add `FOOTBALL_API_KEY` in GitHub **Settings → Secrets and variables → Actions** to enable live 30-minute API-Football fixture syncing (and confirm license tier for commercial display).
2. Submit `https://futbol-libre-live.github.io/sitemap.xml` inside Google Search Console (verification meta tag is already live) and optionally send your Bing `msvalidate.01` token.
3. Run PageSpeed Insights (`https://pagespeed.web.dev/`) and Smart TV physical-device checks post-launch.
4. Optional upgrade: move behind Cloudflare Pages / custom domain to enable server-emitted `CSP`, `X-Content-Type-Options: nosniff`, `X-Frame-Options`, and `application/linkset+json` headers from `_headers`.
