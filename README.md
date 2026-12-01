# YREN CHART

App (PWA: escritorio y celular) que analiza una canción y genera un chart tipo lead sheet: BPM, compás, tonalidad, secciones y acordes en letras y números Nashville (sin letra de canción). Familia de marca con YREN Live.

## Estructura
| Ruta | Qué es |
|---|---|
| `public/` | Lo que se publica en Cloudflare: `index.html` (app en un solo archivo), `manifest.webmanifest`, `sw.js` (uso sin internet), `config.js`, `icons/`. |
| `src/template.html` | Fuente de la app. Los charts de ejemplo se inyectan al construir. |
| `build.py` | `python build.py` genera `public/index.html` desde `src/template.html` y `samples/`. |
| `wrangler.jsonc` | Cloudflare publica solo `public/` (`npx wrangler deploy`). |
| `tools/make_icons.py` | Regenera los íconos de la PWA. |
| `samples/` | Charts de ejemplo: temas de Nery (salida del motor), chart de referencia de *Te doy gloria* y 5 pruebas sintéticas. |
| `engine/` | Motor de análisis (Python, librosa + FastAPI). Ver `engine/README.md`. |
| `render.yaml` | Receta para desplegar el motor en Render. |

## Flujo de trabajo
1. Editar `src/template.html` → `python build.py` → revisar `public/index.html`.
2. Subir a `main`: Cloudflare compila y publica solo.

## Conectar el motor (único paso que falta para analizar canciones reales)
1. Desplegar el motor: **Railway** (el que se usa hoy): servicio desde este repo con *Root Directory* `/engine`, dominio público al puerto 8080. El motor necesita ~1 GB de RAM para una canción de 4–5 min. Render (`render.yaml`, plan con 2 GB) y Fly también sirven con `engine/Dockerfile`.
2. Copiar la dirección `https://…` del servicio.
3. Pegarla en la app, en **Perfil → Servidor del motor → Guardar** (o fijarla para todos en `public/config.js`, campo `engineUrl`).
4. Subir una canción: la app envía el audio, el servidor devuelve el chart y borra el audio.

## Estado (2026-11-30)
- App: biblioteca, nueva canción (subir → analizar → revisar), Letras / Nashville / Ambos, transposición, compases dudosos resaltados, editor por compás, duplicados por SHA-256, perfil con preferencias, **PDF / Imprimir**, **instalable como PWA y con uso sin internet**, conexión al motor configurable.
- Motor v0.1.3: BPM exacto en la primera canción real (136); acordes ~85 % por compás en *Te doy gloria* completa (una sola canción de verdad). Probado de punta a punta con la app (153 compases en ~17 s).
- **Hoja A4**: el PDF/impresión siempre sale en **1 hoja** (compases por fila y zoom calculados; repeticiones compactadas |: :|). Formato tipo lead-sheet (clave, armadura, compás, recuadros de sección).
- **Cifra de referencia**: pegar la cifra (solo se leen los acordes) para verificar y corregir el análisis.
- **Pendiente**: desplegar el servidor del motor (la imagen Docker aún no se ha construido); login con aprobación (en pausa hasta decidir la sesión de Supabase); base de datos compartida; sus/dim/add9; compases 6/8; dominio propio.

## Motor en local
`cd engine && pip install -r requirements.txt && python -m yren_engine audio.mp3 -o chart.json`
o el servidor: `uvicorn yren_engine.server:app --port 8000`.
