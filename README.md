# Fútbol Libre (`futbol-libre-live.github.io`)

Sitio estático ligero en español con agenda verificada de partidos (horarios UTC convertidos automáticamente a la zona horaria del visitante) y guías oficiales de canales deportivos. Alojado en **GitHub Pages** sin paso de compilación ni dependencias externas de runtime.

## Estructura del proyecto

```text
.
├── index.html                        # Portada, agenda interactiva, visor oficial, canales, ligas, guía y 9 FAQs
├── 404.html                          # Página de error 404 (noindex,follow)
├── deportes/index.html               # Directorio de ligas, canales y cobertura regional
├── canales/<slug>/index.html         # 8 guías de canales oficiales (espn, tudn, fox-sports-mexico, dazn, fifa-plus, uefa-tv, claro-sports, vix)
├── nosotros/                         # Páginas informativas/legales (noindex,follow, fuera de sitemap.xml)
├── contacto/
├── politica-de-privacidad/
├── terminos-y-condiciones/
├── descargo-de-responsabilidad/
├── dmca/
├── data/matches.json                 # Fuente única y actualizable de partidos (UTC)
├── assets/
│   ├── css/styles.css                # Hoja de estilos responsiva (Poppins + Inter, header/footer oscuro con grilla)
│   ├── js/app.js                     # Carga de agenda, filtros, reloj local, estado en vivo y visor seguro
│   ├── images/canales/*.jpg          # 8 miniaturas progresivas originales (640x360)
│   ├── og-image.png                  # Imagen Open Graph (1200x630)
│   └── icon-192.png / icon-512.png / apple-touch-icon.png
├── favicon.svg                       # Logotipo e icono vectorial
├── robots.txt                        # Reglas de rastreo + Content-Signal para agentes
├── sitemap.xml                       # 10 URLs indexables + 17 entradas image:image
├── llms.txt / llms-full.txt          # Documentación legible para LLM/agentes
├── openapi.json                      # Especificación OpenAPI 3.1 de GET /data/matches.json
├── .well-known/
│   ├── api-catalog / api-catalog.json
│   └── security.txt
├── _headers                          # Cabeceras HTTP de seguridad (para uso futuro con Cloudflare Pages / Netlify)
├── manifest.webmanifest              # Web App Manifest
├── .nojekyll                         # Desactiva Jekyll en GitHub Pages para servir /.well-known/
└── .github/workflows/schedule-check.yml
```

## Desarrollo local

No requiere Node.js ni build:

```bash
python3 -m http.server 8000
```

Abre `http://localhost:8000/` en el navegador.

## Actualizar la agenda de partidos

Edita `data/matches.json` añadiendo partidos en formato ISO 8601 UTC (`kickoffUtc`). El workflow `.github/workflows/schedule-check.yml` valida automáticamente el JSON, XML y avisa si todos los partidos quedaron en el pasado (cada lunes a las 06:00 UTC y en cada push a `main` que toque `data/matches.json`, `sitemap.xml` u `openapi.json`).

## Despliegue

1. Todo push a la rama `main` despliega automáticamente en **GitHub Pages** (`https://futbol-libre-live.github.io/`).
2. Al cambiar CSS o JS, incrementa el parámetro `?v=...` en las etiquetas `<link>` y `<script>` para evitar caché antigua en el navegador.

## Seguridad y notas de producción

- `assets/js/app.js` escapa contenido dinámico (`escapeHtml`), valida URLs `https://` (`safeHttpsUrl`), aplica `sandbox` en cualquier `<iframe>` autorizado y no usa `eval`, `document.write`, `localStorage` ni cookies.
- Todos los enlaces externos `target="_blank"` incluyen `rel="nofollow noopener noreferrer"`.
- GitHub Pages no permite cabeceras HTTP personalizadas (`CSP`, `X-Content-Type-Options`, `X-Frame-Options`); si se migra a un dominio propio tras Cloudflare Pages/Netlify, `_headers` ya las incluye listas para producción.
- No se alojan ni retransmiten streams no autorizados.
