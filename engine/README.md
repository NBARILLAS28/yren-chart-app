# YREN CHART · motor de análisis (v0.2)

Recibe una canción (mp3, wav, m4a, flac…) y devuelve un chart en el JSON de YREN CHART:
BPM, compás, tonalidad, acordes por compás, secciones (A, B, C…), cambios de tonalidad y una
confianza `q` (0–1) por compás para que la app marque lo que hay que revisar.

## Instalar y probar
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
# mp3/m4a necesitan ffmpeg instalado en el sistema (wav y flac no)
python -m yren_engine mi_cancion.mp3 -o chart.json
```
Opciones: `--title`, `--bpm-hint 80`, `--meter 3|4`, `--tempo-scale 0.5|1|2` (medio tiempo / doble).
Tarda ~10–25 s por canción de 4 minutos.

## API (para la app)
```bash
uvicorn yren_engine.server:app --port 8000
# POST /analyze  (multipart: file, y opcionales title, bpm_hint, meter, tempo_scale)
```
El audio se borra al terminar; solo se devuelve el chart y sus hashes. Hay un `Dockerfile` para
Render / Railway / Fly (sin probar aún en un servidor real).

## Qué devuelve
```json
{ "title": "...", "key": "C", "time": "4/4", "bpm": 92,
  "bars": [ {"c": "C", "m": "A", "q": 1.0}, {"c": "Am", "q": 1.0}, {"c": "F G", "q": 0.9, "k": "D", "dbl": true}, ... {"fin": true} ],
  "meta": { "file_sha256": "...", "audio_sha256": "...", "tonic": "Am", "bpm_alt": 184,
            "key_confidence": 1.0, "meter_confidence": 0.9, "bar_times": [0.0, 2.6, ...],
            "sections": [{"start_bar": 1, "label": "A"}], "warnings": [] } }
```
- `c` acordes del compás (ausente = sigue el anterior) · `m` letra de ensayo · `k` cambio de tonalidad desde ese compás · `q` confianza.
- `key` es la **armadura** (mayor relativa). Si la canción es menor, `meta.tonic` trae p. ej. "Am" y los números Nashville salen respecto a la mayor relativa (6m = tónica).
- `file_sha256` detecta archivos idénticos; `audio_sha256` detecta el mismo audio decodificado con otras etiquetas/metadatos.

## Cómo funciona (resumen)
1. SHA-256 del archivo y del audio decodificado (anti-duplicados exactos).
2. Separación armónica/percusiva → seguimiento de beats; BPM por regresión sobre todos los beats; los beats perdidos al inicio/final se extrapolan.
3. Compás 3/4 vs 4/4 y primer tiempo fuerte: cambio armónico + graves + flujo de onsets plegados por compás.
4. Tonalidad: perfiles Krumhansl-Schmuckler sobre cromagrama.
5. Acordes: 60 plantillas (mayor, menor, 7, maj7, m7 × 12 raíces) con sesgo hacia la tonalidad y suavizado Viterbi por beat.
6. Secciones: novedad por tablero sobre frases de 4 compases (un bucle repetido no cuenta como sección), con preferencia por la cuadrícula de 4 compases.
7. Cambios de tonalidad: solo si son fiables y persisten en la sección siguiente.

## Precisión medida (audio sintético con respuesta conocida)
`python tests/make_test_audio.py tests/audio && python tests/evaluate.py tests/audio`

| Canción de prueba | BPM | Compás | Tono | Acordes exactos | Secciones |
|---|---|---|---|---|---|
| Pop en Do, 4/4, 3 secciones | 92 ✔ | ✔ | ✔ | 48/48 | ✔ exactas |
| Vals en Sol, 3/4 | 120 ✔ | ✔ | ✔ | 24/24 | — |
| Modulación Do → Re | 100 ✔ | ✔ | ✔ | 32/32 | ✔ + cambio a Re en el compás 17 |
| Acordes con séptima (Cmaj7, Am7, Dm7 G7) | 80 ✔ (detectó 160, ajustó) | ✔ | ✔ | 24/24 | ✔ |
| Pop con 2 s de silencio inicial | 92 ✔ | ✔ | ✔ | 48/48 | ✔ |
| Pop con melodía encima + deriva de tempo ±3 % + ruido | 96 ✔ | ✔ | ✔ | 47/48 | ±1 compás |

**Ojo:** son pruebas sintéticas limpias (pad + bajo + batería). Sirven para verificar que la lógica
es correcta, **no** garantizan la misma precisión con música real grabada (voces, guitarras
saturadas, reverb, tempo humano). Lo esperable en música real: BPM y tonalidad bien la mayoría de
las veces; acordes aproximados (sobre todo extensiones, inversiones y acordes rápidos); secciones
con ±1–2 compases de error. Por eso el editor y la confianza `q` son parte del producto.

## Cambios v0.1.1
- Rastreador de pulso propio (numpy puro) en lugar de `librosa.beat.beat_track`: la versión con numba de librosa se cerraba de golpe (segfault) con algunos audios y versiones de numpy.
- La extrapolación de beats hacia atrás admite hasta medio pulso antes del inicio del audio, para no perder el primer compás cuando la canción arranca de golpe.
- Primera prueba con canciones reales (2 temas de Nery): sin verdad conocida; BPM, tono y compás se validan de oído.

## Cambios v0.1.2
- Secciones: duración mínima de 8 compases, novedad a dos escalas (8 y 16 compases) y solo se conservan los cambios más fuertes (aprox. 1 por cada 18 compases). En 3 temas reales bajaron de 9–15 secciones a 4–5.
- Las secciones muy parecidas entre sí repiten la letra de ensayo (A, B, A…).

## Cambios v0.1.3 (acordes)
- **Lectura del bajo**: cromagrama de graves (C1–B3) por beat; la nota del bajo suma al puntaje de la fundamental del acorde (y, menos, de su quinta y tercera para inversiones). Con la canción *Home for Christmas* el acuerdo bajo–fundamental subió de 63 % a 76 %.
- **Fase del pulso**: si el rastreador se engancha a la corchea (p. ej. hi-hats en contratiempo), se desplaza la rejilla hasta donde caen los graves. Arregló el vals de prueba (de 20/24 a 24/24 compases exactos).
- En 3/4 cada compás lleva un solo acorde (el cambio a mitad de compás es raro y poco fiable).
- `tests/make_test_audio.py` ahora genera también canciones "densas" (melodía fuerte, reverb, novena añadida, línea de bajo con quinta).
- Probado: en audio sintético las fundamentales salen 100 % bien; en audio real no hay verdad conocida, así que la mejora se mide solo de forma indirecta.

## Referencia real: "Te doy gloria"
- `tests/reference/te_doy_gloria.chart.json`: transcripción (solo acordes) del chart de J. Andrés Dobrosky Vargas, 57 compases, 140 BPM, Do mayor.
- `tests/compare_loop.py` compara las fundamentales del motor con un bucle (C-G-Am-F, 2 compases cada uno) buscando el mejor desfase. Con el audio de Nery (grabación a 136 BPM; el chart está escrito a 140): 94 % de acierto en los compases 17–88. El motor midió 136.02 BPM.

### Canción completa (forma tocada, dada por Nery)
Forma: Intro, Estrofa, Coro x2, Estrofa 2, Coro x2, Puente x4, Coro x2. `tests/compare_te_doy_gloria.py` expande el chart de referencia según esa forma y compara compás por compás (153 compases del audio):

| Zona (compases) | Qué es | Raíz | Raíz + mayor/menor |
|---|---|---|---|
| 1–18 | Intro (C) | 72 % | 72 % |
| 19–90 | Estrofas y Coros (C-G-Am-F, 9 frases de 8) | 88 % | 88 % |
| 91–114 | Puente (F-G-Am-Em, 6 vueltas) | 75 % | 75 % |
| 115–130 | Pedal de C sin cambios claros | sin referencia | — |
| 131–146 | Coro final x2 | 94 % | 94 % |
| 147–153 | Final (C) | 100 % | 100 % |
| **Total** | 137 compases evaluados | **84.7 %** | **84.7 %** |

- Modo indulgente: el Em del puente suena sobre bajo en C y el motor lo lee C/Cmaj7 (mismas notas); si se acepta, el total sube a 89.1 %. Si solo se exige el primer acorde de cada compás (las anticipaciones a media barra no cuentan como error), 93.4 %.
- La fase del ciclo de 8 compases (frases que empiezan en el compás 19) es la que mejor encaja: 88 % contra 50 % o menos con el ciclo corrido ±1 o ±2 compases.
- Caveat: las zonas se delimitaron leyendo la propia salida del motor y los 16 compases de pedal no se evaluaron, así que el 84.7 % es optimista. Es una sola canción.
- El audio no tiene pre-coro (Am-G-C-F) como el chart: las 9 frases entre 19 y 90 encajan con C-G-Am-F. La forma dada (2 estrofas + 4 coros) suma 8 frases y el audio trae 9; no se pudo saber cuál sobra.
- Errores típicos: primeros 2 compases (G7, fade-in), compases 17–18 (Fmaj7 en lugar de C: posible turnaround de la intro que el chart no anota), anticipaciones de acorde a media barra.

## Límites conocidos
- Solo reconoce mayor, menor, 7, maj7 y m7 (sin dim, sus, add9, inversiones ni slash chords todavía).
- Compases 3/4 y 4/4. Compases compuestos (6/8, 12/8) se leerán como 3/4 o 4/4 según el pulso; usa `--meter`/`--tempo-scale` o el editor.
- Octava de tempo: pasa de ~150 BPM se asume medio tiempo (con aviso y alternativa en `meta.bpm_alt`).
- Cambios de tempo grandes dentro de la canción no están soportados.
- Un cambio de tonalidad que regresa a la tonalidad original en la sección siguiente se ignora.

## Siguientes pasos sugeridos
1. Probar con 10–20 canciones reales de Nery (con chart conocido) y medir; ahí se decide si basta o si conviene un reconocedor de acordes con aprendizaje profundo.
2. Huella de audio Chromaprint para duplicados "casi iguales" (otra grabación/otra codificación).
3. Más calidades de acorde (sus4, dim, add9, slash) y compases compuestos.

## Memoria (v0.1.4)
Una canción de 4,5 min pasó de ~900 MB a ~600 MB de pico (medido con el servidor completo). Cambios: HPSS por tramos de 20 s con margen de 2,5 s, carga del audio por bloques, RMS por bloques y señales en float32. El resultado del análisis no cambia (mismos acordes, BPM, tonalidad y secciones en las pruebas reales y sintéticas). Además: un análisis a la vez y límite de 6 min por canción (`YREN_MAX_MIN`, por defecto 6) para no pasar de 1 GB. Con más RAM se puede subir el límite.


## v0.2.0 · modo con cifra de referencia
Opcional: campo `reference` (texto pegado de una cifra, p. ej. de CifraClub). **Solo se usan los símbolos de acordes; la letra nunca sale del dispositivo ni se guarda.**
- El vocabulario de acordes se restringe a los de la cifra (penalización suave 0.18) y una matriz de bigramas favorece las progresiones que la cifra contiene.
- Busca la transposición/cejilla (12 desplazamientos) por puntaje penalizado.
- Corrige anticipaciones (*push*) y escribe las extensiones exactas (sus2/sus4/dim/m7b5 solo si la cifra las trae).
- Verificación por compás: `v=1` audio y cifra coinciden, `v=2` guiado por la cifra, `u` = acorde solo del audio. `meta.reference` trae `audio_in_ref_pct`, `ref_in_audio_pct`, `verified`, `guided`, `agree_pct`, `match`.
- CLI: `python -m yren_engine audio.mp3 --reference cifra.txt -o chart.json`. Evaluación: `python tests/evaluate_reference.py <carpeta con truth.json + wavs>`.
- Límite: una cifra de otra canción con la misma progresión no se detecta de forma fiable; sin cifra no hay sus/dim, y los bajos invertidos (slash) no se detectan.
