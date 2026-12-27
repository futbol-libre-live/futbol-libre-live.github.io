# Política de seguridad — Fútbol Libre

## Reportar una vulnerabilidad de forma privada

No publiques vulnerabilidades de seguridad en issues públicos.

1. Usa **GitHub Private Vulnerability Reporting** en este repositorio:
   `https://github.com/futbol-libre-live/futbol-libre-live.github.io/security/advisories/new`
2. Incluye los pasos para reproducir el problema, la URL afectada y el impacto estimado.
3. Objetivo de respuesta inicial: dentro de 72 horas.

## Alcance

- Sitio estático: `https://futbol-libre-live.github.io/`
- Scripts de sincronización y prerenderizado en `scripts/`
- Flujos de trabajo de GitHub Actions en `.github/workflows/`
- Datos públicos en `data/matches.json` y `data/health.json`

## Archivo security.txt

Consulta [`/.well-known/security.txt`](https://futbol-libre-live.github.io/.well-known/security.txt) (RFC 9116).
