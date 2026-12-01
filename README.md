# YREN CHART

App (PWA: escritorio y celular) que analiza una canción y genera un chart tipo lead sheet: BPM, compás, tonalidad, secciones y acordes en letras y números Nashville (sin letra de canción). Familia de marca con YREN Live.

## Estructura
| Ruta | Qué es |
|---|---|
| `index.html` | App completa en un solo archivo (lo que se publica). |
| `src/template.html` | Fuente de la app. Los charts de ejemplo se inyectan al construir. |
| `build.py` | `python build.py` genera `index.html` desde `src/template.html` y `samples/`. |
| `samples/real/` | Charts de temas de Nery (salida del motor) y el chart de referencia de *Te doy gloria*. |
| `samples/demo/` | 5 canciones sintéticas de prueba. |
| `engine/` | Motor de análisis (Python, librosa + FastAPI). Ver `engine/README.md`. |

## Estado (2026-11-30)
- Prototipo de la app: biblioteca, nueva canción (subir → analizar → revisar), chart con Letras / Nashville / Ambos, transposición, compases dudosos resaltados, editor por compás, detección de duplicados por SHA-256, perfil con preferencias.
- Motor v0.1.3: BPM exacto en la primera canción real (136), acordes ~85 % por compás en *Te doy gloria* completa (una sola canción de verdad).
- **Pendiente**: desplegar el servidor del motor y conectarlo a la app; login con aprobación (en pausa hasta decidir la sesión de Supabase); exportar PDF; sus/dim/add9; compases 6/8.

## Publicar la app
Es un sitio estático: publicar la raíz del repo (`index.html`) en Cloudflare Workers/Pages conectado a este repositorio.

## Motor
`cd engine && pip install -r requirements.txt && python -m yren_engine audio.mp3 -o chart.json`
