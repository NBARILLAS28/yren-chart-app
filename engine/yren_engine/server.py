"""API mínima para el motor:  uvicorn yren_engine.server:app --host 0.0.0.0 --port 8000

POST /analyze  (multipart: file, y opcionales title, bpm_hint, meter, tempo_scale, reference) → JSON del chart
  reference = solo los acordes de una cifra (sin letra); sirve de vocabulario y de verificación cruzada.
GET  /health
El archivo de audio se borra apenas termina el análisis; solo se devuelve el chart y sus hashes.
"""
import asyncio
import os
import tempfile

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware

from .analyze import ENGINE_VERSION, analyze

MAX_MB = int(os.environ.get("YREN_MAX_MB", "40"))
_busy = asyncio.Semaphore(1)  # un análisis a la vez: cada uno usa ~0,5 GB de RAM
app = FastAPI(title="YREN CHART · motor de análisis", version=ENGINE_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in os.environ.get("YREN_ORIGINS", "").split(",") if o] or ["*"],
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"ok": True, "engine": ENGINE_VERSION}


@app.post("/analyze")
async def analyze_endpoint(
    file: UploadFile = File(...),
    title: str = Form(None),
    bpm_hint: float = Form(None),
    meter: int = Form(None),
    tempo_scale: float = Form(None),
    reference: str = Form(None),
):
    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix not in {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"}:
        raise HTTPException(415, "Formato no soportado. Usa mp3, wav, m4a, flac, ogg o aac.")
    size = 0
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > MAX_MB * (1 << 20):
                tmp.close()
                os.unlink(tmp.name)
                raise HTTPException(413, f"El archivo supera {MAX_MB} MB.")
            tmp.write(chunk)
    try:
        async with _busy:
            return await run_in_threadpool(
                analyze, tmp.name, title or os.path.splitext(file.filename or "")[0] or None, bpm_hint, meter, tempo_scale, None, (reference or "")[:6000]
            )
    except ValueError as e:
        raise HTTPException(422, str(e))
    finally:
        os.unlink(tmp.name)
