# Security, Privacy, Legal & Reliability Audit Report

**Target:** `https://futbol-libre-live.github.io/`
**Repository:** `futbol-libre-live/futbol-libre-live.github.io`
**Audit Date:** 2026-12-27

> Security headers alone do not make an application secure. This report documents actual static checks, live observations, architectural controls, and open risks.

---

## 1. Architecture & Attack Surface

- **Runtime:** Pure static site served via GitHub Pages (`HTTP/2`, `HSTS max-age=31556952`). No server-side session auth, no cookies, no user database, no admin HTTP endpoints exposed to the internet.
- **Data ingestion:** Runs inside isolated GitHub Actions runners (`scripts/sync_fixtures.py`) using `FOOTBALL_API_KEY` from encrypted repository secrets.
- **Admin overrides:** Managed strictly via Git (`data/overrides.json` + `scripts/admin_override.py`) — zero public admin panel or writable web endpoint.
- **Third-party runtime dependencies loaded by browsers:** Only `fonts.googleapis.com` and `fonts.gstatic.com`. Zero ad networks, zero analytics trackers, zero third-party JS SDKs.

## 2. Checks Executed & Results

| Check | Result | Notes |
|---|---|---|
| Hardcoded secrets / `.env` / `.pem` / `.key` scan | **PASS** | 0 secret files or hardcoded tokens detected. |
| Unsafe JS sinks (`eval`, `Function`, `document.write`, `localStorage`, `document.cookie`) | **PASS** | 0 occurrences in `assets/js/app.js`. |
| Unsafe Python sinks (`shell=True`, `pickle`, `yaml.load`, `exec`, `eval`) | **PASS** | 0 occurrences across `scripts/*.py`. |
| HTML inline event handlers (`onclick`, `onload`, etc.) | **PASS** | 0 occurrences across all 18 HTML pages. |
| SQL injection review (`scripts/sync_fixtures.py`) | **PASS** | Column names enforced by strict `allowed` allowlist; all values parameterized with `?`. |
| DOM XSS review (`innerHTML` in `assets/js/app.js`) | **MITIGATED (Low risk)** | All interpolated strings pass through `escapeHtml()` and URLs through `safeHttpsUrl()` (`https:` only). Future hardening: migrate remaining `innerHTML` calls to DOM APIs (`createElement`/`textContent`). |
| Outbound links & tabnabbing | **PASS** | All `target="_blank"` links include `rel="nofollow noopener noreferrer"`. |
| Iframe sandboxing | **PASS** | Permitted embeds use `sandbox="allow-scripts allow-same-origin allow-presentation"` + `referrerpolicy="strict-origin-when-cross-origin"`. |
| Dependency updates | **CONFIGURED** | `.github/dependabot.yml` monitors `github-actions` weekly; runtime uses stdlib Python + vanilla JS/CSS (zero npm/PyPI runtime deps). |
| SQLite backup & restore verification | **PASS** | `scripts/backup_and_verify.py` performs online WAL-safe backup + isolated restore + `PRAGMA integrity_check`. |
| Live uptime monitoring | **CONFIGURED** | `.github/workflows/security-and-uptime.yml` runs every 6 hours and on every push to `main`. |
| Private vulnerability disclosure | **CONFIGURED** | `SECURITY.md` + `/.well-known/security.txt` (RFC 9116). |

## 3. Privacy, Legal & Compliance Review

- **No unauthorized broadcasts:** Zero scraped or pirated video iframes. All broadcaster cards link strictly to verified official portals.
- **Regional rights & independent disclaimer:** Clearly disclosed on homepage, channel pages, `/descargo-de-responsabilidad/`, `/dmca/`, and `/terminos-y-condiciones/`.
- **Cookies / consent:** No analytics or tracking cookies are set by this site; no cookie consent banner is currently required.
- **Legal/info pages:** `/nosotros/`, `/contacto/`, `/politica-de-privacidad/`, `/terminos-y-condiciones/`, `/descargo-de-responsabilidad/`, `/dmca/` are complete, semantically structured, and set to `noindex,follow`.
- **API licensing:** `scripts/sync_fixtures.py` targets API-Football v3. Before commercial monetization, confirm your active API-Football subscription tier covers your intended traffic and display rights.

## 4. Open Risks & Operational Limitations

1. **GitHub Pages HTTP headers:** Native GitHub Pages cannot emit custom `CSP`, `X-Content-Type-Options: nosniff`, `X-Frame-Options`, `Permissions-Policy`, or `application/linkset+json` headers. `_headers` is ready in the repo if you migrate behind Cloudflare Pages or Netlify.
2. **Inline scripts in HTML:** Small nav-toggle scripts and JSON-LD require `'unsafe-inline'` in the planned `_headers` CSP until externalized into `assets/js/nav.js`.
3. **API key not yet configured:** Automated fixture syncing logs `skipped_no_key` and preserves the verified static snapshot until `FOOTBALL_API_KEY` is added in GitHub Actions Secrets.
4. **Deployment rollback procedure:** To roll back a bad release, run `git revert <bad-commit-sha> && git push origin main`. GitHub Pages rebuilds automatically in ~30–60 seconds.
5. **External URL monitoring:** `https://www.foxsports.com.mx/` is confirmed as the official domain, though one local network check failed DNS resolution; monitor from target regions if needed.
