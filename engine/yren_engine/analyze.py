"""YREN CHART · motor de análisis de audio.

Entra un archivo de audio, sale un chart en el modelo JSON de YREN CHART:

    {title, key, time, bpm, bars:[{c, m, k, q, fin}], meta:{...}}

Pasos: hash → carga → tempo y beats → compás y primer tiempo fuerte → tonalidad
→ acordes (plantillas + Viterbi) → compases → secciones → cambios de tonalidad.

Todo es análisis de señal clásico (librosa). Es una APROXIMACIÓN: BPM y tonalidad
suelen salir bien; acordes y secciones se deben revisar en el editor (por eso cada
compás lleva una confianza `q` de 0 a 1).
"""
from __future__ import annotations

import hashlib
import os
import re
from typing import Callable, Optional

import librosa
import numpy as np
import scipy.ndimage
import scipy.signal

ENGINE_VERSION = "0.2.0"
SR = 22050
HOP = 512

SHARP_KEY_PCS = {7, 2, 9, 4, 11, 6}  # G D A E B F#
SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
MAJOR_KEY_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

# Perfiles Krumhansl-Schmuckler
KS_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KS_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
MAJOR_SCALE = {0, 2, 4, 5, 7, 9, 11}

# calidades de acorde reconocidas: sufijo -> intervalos
QUALITIES = {
    "": [0, 4, 7],
    "m": [0, 3, 7],
    "7": [0, 4, 7, 10],
    "maj7": [0, 4, 7, 11],
    "m7": [0, 3, 7, 10],
    # solo disponibles cuando la cifra de referencia las trae (sin referencia se descartan)
    "sus4": [0, 5, 7],
    "sus2": [0, 2, 7],
    "dim": [0, 3, 6],
    "m7b5": [0, 3, 6, 10],
}
BASE_SUFFIXES = ("", "m", "7", "maj7", "m7")
# penalización: preferir tríadas salvo que la séptima se oiga claramente
QUALITY_PENALTY = {"": 1.0, "m": 1.0, "7": 0.95, "maj7": 0.93, "m7": 0.95, "sus4": 0.95, "sus2": 0.95, "dim": 0.95, "m7b5": 0.95}


from .reference import parse_reference, tonic_guess

Progress = Optional[Callable[[str, float], None]]


# ------------------------------------------------------------------ utilidades
def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _z(x) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    return (x - x.mean()) / (x.std() + 1e-9)


def _pc_names(key_pc: int):
    return SHARP_NAMES if key_pc % 12 in SHARP_KEY_PCS else FLAT_NAMES


def _beat_sync(feat: np.ndarray, bounds: np.ndarray) -> np.ndarray:
    cols = []
    for a, b in zip(bounds[:-1], bounds[1:]):
        b = max(int(b), int(a) + 1)
        cols.append(feat[:, int(a):b].mean(axis=1))
    return np.array(cols).T


def _pretty_title(path: str) -> str:
    stem = os.path.splitext(os.path.basename(path))[0]
    stem = re.sub(r"^[0-9a-f]{8}-", "", stem)  # prefijos de subida
    stem = re.sub(r"[_\-]+", " ", stem).strip()
    return stem or "Sin título"


def _hpss_chunked(y: np.ndarray, sr: int, chunk_s: float = 20.0, pad_s: float = 2.5):
    """Separación armónica/percusiva por tramos. El HPSS completo de una canción de 4-5 min
    llega a ~900 MB de RAM (varias copias del espectrograma complejo); por tramos con
    margen de 2,5 s a cada lado el resultado es prácticamente el mismo (los filtros de
    mediana son locales) y el pico baja a una fracción."""
    n = len(y)
    chunk, pad = int(chunk_s * sr), int(pad_s * sr)
    yh = np.empty(n, dtype=np.float32)
    yp = np.empty(n, dtype=np.float32)
    for a in range(0, n, chunk):
        b = min(a + chunk, n)
        lo, hi = max(0, a - pad), min(n, b + pad)
        h, p = librosa.effects.hpss(y[lo:hi])
        yh[a:b] = h[a - lo:a - lo + (b - a)]
        yp[a:b] = p[a - lo:a - lo + (b - a)]
        del h, p
    return yh, yp


def _rms(y: np.ndarray, frame_length: int = 2048, hop: int = HOP, block: int = 1500) -> np.ndarray:
    """Igual que librosa.feature.rms(y)[0] (centrado, relleno de ceros) pero por bloques de
    cuadros: la versión de librosa apila todos los cuadros en memoria (~3 copias de 100 MB)."""
    pad = frame_length // 2
    yp = np.pad(y, (pad, pad), mode="constant")
    n_frames = 1 + len(y) // hop
    out = np.empty(n_frames, dtype=np.float32)
    for k0 in range(0, n_frames, block):
        k1 = min(k0 + block, n_frames)
        seg = yp[k0 * hop:(k1 - 1) * hop + frame_length]
        out[k0:k1] = librosa.feature.rms(y=seg, frame_length=frame_length, hop_length=hop, center=False)[0][:k1 - k0]
    return out


def _load_audio(path: str, sr_out: int = SR) -> np.ndarray:
    """Carga a mono y sr_out leyendo por bloques (misma señal que librosa.load, pero sin
    tener el MP3 completo en estéreo y a 44,1 kHz en memoria a la vez: ahorra ~180 MB).
    Si libsndfile no puede abrir el formato (m4a/aac), vuelve a librosa.load."""
    try:
        import soundfile as sf
        import soxr
        with sf.SoundFile(path) as f:
            rs = soxr.ResampleStream(f.samplerate, sr_out, 1, dtype="float32", quality="HQ")
            block, outs = 1 << 18, []
            while True:
                x = f.read(block, dtype="float32", always_2d=True)
                last = len(x) < block
                outs.append(rs.resample_chunk(x.mean(axis=1) if len(x) else np.zeros(0, np.float32), last=last))
                if last:
                    break
        return np.concatenate(outs).astype(np.float32, copy=False)
    except Exception:
        y, _ = librosa.load(path, sr=sr_out, mono=True)
        return y


# ------------------------------------------------------------------ tonalidad
def estimate_key(chroma_mean: np.ndarray) -> dict:
    """Devuelve tónica, modo, tonalidad escrita (armadura = mayor relativa) y confianza."""
    rows = []
    for tonic in range(12):
        for mode, prof in (("major", KS_MAJOR), ("minor", KS_MINOR)):
            r = float(np.corrcoef(chroma_mean, np.roll(prof, tonic))[0, 1])
            key_class = tonic if mode == "major" else (tonic + 3) % 12
            rows.append((r, tonic, mode, key_class))
    rows.sort(reverse=True)
    best = rows[0]
    other = max(r for r in rows if r[3] != best[3])
    return {
        "tonic_pc": best[1],
        "mode": best[2],
        "key_pc": best[3],  # mayor relativa (armadura)
        "r": best[0],
        "margin": best[0] - other[0],
    }


# ------------------------------------------------------------------ acordes
def _build_templates():
    names, mats = [], []
    for root in range(12):
        for suffix, ivs in QUALITIES.items():
            t = np.zeros(12)
            # pesos: raíz 1.0, tercera 0.9, quinta 0.8, séptima 0.55
            weights = [1.0, 0.9, 0.8, 0.55]
            for k, iv in enumerate(ivs):
                t[(root + iv) % 12] = weights[k]
            t /= np.linalg.norm(t)
            names.append((root, suffix))
            mats.append(t)
    return names, np.array(mats)


TEMPLATE_NAMES, TEMPLATES = _build_templates()


BASS_WEIGHT = 0.18


BASE_IDX = np.array([i for i, (_, sf) in enumerate(TEMPLATE_NAMES) if sf in BASE_SUFFIXES])
_THIRD = {"m": 3, "m7": 3, "dim": 3, "m7b5": 3, "sus4": 5, "sus2": 2}


def _score_matrix(cb_norm: np.ndarray, key_pc: int, bass: Optional[np.ndarray] = None):
    """cb_norm: (12, n_beats) con norma 1; bass: (12, n_beats) distribución del bajo (suma 1).
    Devuelve (coseno, puntaje) de cada plantilla en cada beat."""
    cos = TEMPLATES @ cb_norm  # (n_estados, n_beats)
    score = cos.copy()
    if bass is not None:
        # el bajo suele tocar la fundamental (o la quinta/tercera en inversiones)
        for si, (root, suffix) in enumerate(TEMPLATE_NAMES):
            third = _THIRD.get(suffix, 4)
            score[si] += BASS_WEIGHT * (bass[root] + 0.35 * bass[(root + 7) % 12] + 0.2 * bass[(root + third) % 12])
    scale = {(key_pc + s) % 12 for s in MAJOR_SCALE}
    for si, (root, suffix) in enumerate(TEMPLATE_NAMES):
        pcs = {(root + iv) % 12 for iv in QUALITIES[suffix]}
        bonus = 1.05 if pcs <= scale else 1.0
        score[si] *= QUALITY_PENALTY[suffix] * bonus
    return cos, score


def _decode(cos: np.ndarray, score: np.ndarray, idx: np.ndarray):
    """Viterbi sobre el subconjunto de estados `idx`. Devuelve (estado global por beat, coseno por beat)."""
    sub = score[idx]
    beta = 14.0
    prob = np.exp(beta * (sub - sub.max(axis=0, keepdims=True)))
    prob /= prob.sum(axis=0, keepdims=True)
    trans = librosa.sequence.transition_loop(len(idx), 0.80)
    path = idx[librosa.sequence.viterbi(prob, trans)]
    conf = cos[path, np.arange(cos.shape[1])]
    return path, conf


def _chord_states(cb_norm: np.ndarray, key_pc: int, bass: Optional[np.ndarray] = None):
    """Modo libre: solo las 5 calidades base (comportamiento de siempre)."""
    cos, score = _score_matrix(cb_norm, key_pc, bass)
    return _decode(cos, score, BASE_IDX)


REF_PENALTY = 0.18
P_STAY = 0.80
P_GRAMMAR = 0.17   # masa de probabilidad para cambios que la cifra trae (A -> B)


def _chord_states_ref(cos: np.ndarray, score: np.ndarray, allowed: set, bigrams: Optional[set] = None):
    """Modo con referencia: los acordes que la cifra trae compiten normal; los demás pierden REF_PENALTY.
    `bigrams` ({((raiz, calidad), (raiz, calidad))}) vuelve más probables los cambios que la cifra contiene."""
    ok = np.array([(r, sf) in allowed for r, sf in TEMPLATE_NAMES])
    s2 = score.copy()
    s2[~ok] -= REF_PENALTY
    idx = np.array([i for i, (_, sf) in enumerate(TEMPLATE_NAMES) if sf in BASE_SUFFIXES or ok[i]])
    if not bigrams:
        path, conf = _decode(cos, s2, idx)
        return path, conf, float(s2[path, np.arange(cos.shape[1])].mean())
    n = len(idx)
    names = [TEMPLATE_NAMES[i] for i in idx]
    trans = np.zeros((n, n))
    for a_ in range(n):
        succ = [b_ for b_ in range(n) if b_ != a_ and (names[a_], names[b_]) in bigrams]
        others = [b_ for b_ in range(n) if b_ != a_ and b_ not in succ]
        trans[a_, a_] = P_STAY
        rest = 1.0 - P_STAY
        if succ and others:
            trans[a_, succ] = P_GRAMMAR / len(succ)
            trans[a_, others] = (rest - P_GRAMMAR) / len(others)
        elif succ:
            trans[a_, succ] = rest / len(succ)
        else:
            trans[a_, others] = rest / len(others)
    sub = s2[idx]
    prob = np.exp(14.0 * (sub - sub.max(axis=0, keepdims=True)))
    prob /= prob.sum(axis=0, keepdims=True)
    path = idx[librosa.sequence.viterbi(prob, trans)]
    cols = np.arange(cos.shape[1])
    return path, cos[path, cols], float(s2[path, cols].mean())


def _push_fix(states: np.ndarray, bpb: int) -> np.ndarray:
    """Una anticipación (el acorde siguiente entra en el ÚLTIMO tiempo del compás) se escribe en el compás
    siguiente, como lo haría un músico. Solo corrige empujes de 1 tiempo."""
    st = states.copy()
    n_bars = len(st) // bpb
    for i in range(n_bars - 1):
        last, prev, nxt = i * bpb + bpb - 1, i * bpb + bpb - 2, (i + 1) * bpb
        if st[last] != st[prev] and st[last] == st[nxt]:
            st[last] = st[prev]
    return st


def _chord_label(state: int, key_pc: int, disp: Optional[dict] = None) -> str:
    root, suffix = TEMPLATE_NAMES[state]
    if disp and (root, suffix) in disp:
        suffix = disp[(root, suffix)]   # p. ej. maj7 -> maj9, "" -> add9, según la cifra
    return _pc_names(key_pc)[root] + suffix


# ------------------------------------------------------------------ secciones
def _sections(bar_feats: np.ndarray, min_len: int = 8) -> list[int]:
    """Índices de compás donde empieza cada sección (siempre incluye 0).

    Se promedian las características en frases de 4 compases (así un bucle de acordes
    que se repite no parece "cambio") y se busca la novedad con un núcleo de tablero,
    a dos escalas (8 y 16 compases) para canciones largas. Las secciones duran al menos
    `min_len` compases y se conservan solo los cambios más fuertes (aprox. uno por cada
    18 compases), porque en música real las mezclas cambian de textura constantemente.
    """
    n = bar_feats.shape[0]
    if n < 2 * min_len + 2:
        return [0]
    sm = scipy.ndimage.uniform_filter1d(bar_feats, size=4, axis=0, mode="nearest")
    f = sm - sm.mean(axis=0, keepdims=True)
    f = f / (np.linalg.norm(f, axis=1, keepdims=True) + 1e-9)
    S = f @ f.T
    scales = [16, 8] if n >= 64 else [8 if n >= 16 else 4]
    nov = np.zeros(n)
    for L in scales:
        h = L // 2
        v = np.r_[-np.ones(h), np.ones(h)]
        K = np.outer(v, v)
        P = np.pad(S, h, mode="edge")
        nov += np.array([np.sum(K * P[i:i + L, i:i + L]) for i in range(n)]) / (L * L)
    nov /= len(scales)
    if nov.max() < 0.3:  # umbral absoluto: sin cambio claro no hay secciones
        return [0]
    peaks, _ = scipy.signal.find_peaks(nov, distance=min_len, height=max(0.3, 0.5 * nov.max()))
    peaks = [int(p) for p in peaks if min_len <= p <= n - min_len]
    keep = max(1, round(n / 18))
    peaks = sorted(sorted(peaks, key=lambda p: -nov[p])[:keep])
    return [0] + peaks


def _section_labels(bar_feats: np.ndarray, starts: list[int], n_bars: int, thr: float = 0.82) -> list[str]:
    """Letras de ensayo: una sección que se parece mucho a otra anterior repite su letra."""
    ends = starts[1:] + [n_bars]
    vecs = []
    for a, b in zip(starts, ends):
        v = bar_feats[a:b].mean(axis=0)
        vecs.append(v)
    allm = np.mean(vecs, axis=0)
    vecs = [v - allm for v in vecs]
    labels: list[str] = []
    nxt = 0
    for i, v in enumerate(vecs):
        best, bj = -1.0, -1
        for j in range(i):
            c = float(v @ vecs[j] / (np.linalg.norm(v) * np.linalg.norm(vecs[j]) + 1e-9))
            if c > best:
                best, bj = c, j
        if bj >= 0 and best >= thr:
            labels.append(labels[bj])
        else:
            labels.append(chr(ord("A") + min(nxt, 25)))
            nxt += 1
    return labels


# ------------------------------------------------------------------ principal
def _refine_phase(frames: np.ndarray, low_env: np.ndarray) -> np.ndarray:
    """Desplaza toda la rejilla de beats (±medio pulso) si los graves caen claramente en otra fase."""
    frames = np.asarray(frames, dtype=int)
    if len(frames) < 16:
        return frames
    gap = int(round(np.median(np.diff(frames))))
    env = np.convolve(low_env, np.hanning(3) / np.hanning(3).sum(), mode="same")

    def sc(d: int) -> float:
        fr = frames + d
        fr = fr[(fr >= 0) & (fr < len(env))]
        return float(env[fr].mean()) if len(fr) else 0.0

    base = sc(0)
    best_d, best = 0, base
    for d in range(-int(0.5 * gap), int(0.5 * gap) + 1):
        v = sc(d)
        if v > best:
            best_d, best = d, v
    if abs(best_d) >= max(3, int(0.15 * gap)) and best > 1.25 * base:
        return np.clip(frames + best_d, 0, len(env) - 1)
    return frames


def _track_beats(onset_env: np.ndarray, sr: int, hop: int, start_bpm: float = 110.0, tightness: float = 120.0):
    """Rastreador de pulso (programación dinámica de Ellis, 2007) en numpy puro.

    Sustituye a librosa.beat.beat_track: su versión con numba se cierra de golpe
    (segfault) con algunos audios reales. Devuelve (bpm, frames de beats).
    """
    oe = np.asarray(onset_env, dtype=float)
    sd = oe.std()
    if sd <= 1e-9 or len(oe) < 50:
        return float(start_bpm), np.array([], dtype=int)
    bpm = float(np.atleast_1d(librosa.feature.tempo(onset_envelope=oe, sr=sr, hop_length=hop, start_bpm=start_bpm))[0])
    fpb = max(2.0, round(sr / hop * 60.0 / bpm))
    # puntuación local: envolvente normalizada y suavizada con una gaussiana
    w = np.exp(-0.5 * (np.arange(-fpb, fpb + 1) * 32.0 / fpb) ** 2)
    local = np.convolve(oe / sd, w, mode="same")
    n = len(local)
    cum = np.zeros(n)
    back = np.full(n, -1, dtype=int)
    lo, hi = int(round(-2 * fpb)), int(round(-fpb / 2))   # candidatos previos: de 2 beats a medio beat atrás
    offs = np.arange(lo, hi + 1)
    pen = -tightness * (np.log(-offs) - np.log(fpb)) ** 2
    first = True
    thr = 0.01 * local.max()
    for i in range(n):
        idx = i + offs
        ok = idx >= 0
        if ok.any():
            cand = cum[idx[ok]] + pen[ok]
            j = int(np.argmax(cand))
            best = cand[j]
            cum[i] = local[i] + best
            back[i] = int(idx[ok][j])
        else:
            cum[i] = local[i]
        if first and local[i] > thr:
            first = False
            back[i] = -1
            cum[i] = local[i]
    # último beat: el máximo local de la puntuación acumulada que supere la mediana de picos
    pk = np.flatnonzero((cum[1:-1] > cum[:-2]) & (cum[1:-1] >= cum[2:])) + 1
    if len(pk) == 0:
        return bpm, np.array([], dtype=int)
    tail = int(pk[np.flatnonzero(cum[pk] >= 0.5 * np.median(cum[pk]))[-1]])
    beats = []
    k = tail
    while k >= 0:
        beats.append(k)
        k = int(back[k])
    beats = np.array(beats[::-1], dtype=int)
    # recorta beats iniciales/finales con onsets débiles
    sm = np.convolve(local[beats], np.hanning(5), mode="same")
    th = 0.5 * np.sqrt(np.mean(sm ** 2))
    keep = np.flatnonzero(sm > th)
    if len(keep):
        beats = beats[keep[0]:keep[-1] + 1]
    return bpm, beats



def analyze(
    path: str,
    title: Optional[str] = None,
    bpm_hint: Optional[float] = None,
    meter_hint: Optional[int] = None,
    tempo_scale: Optional[float] = None,
    progress: Progress = None,
    reference: Optional[str] = None,
) -> dict:
    def step(name: str, pct: float):
        if progress:
            progress(name, pct)

    warnings: list[str] = []

    step("hash", 0.03)
    file_sha = sha256_file(path)

    step("load", 0.08)
    y, sr = _load_audio(path), SR
    duration = len(y) / sr
    max_min = float(os.environ.get("YREN_MAX_MIN", "6"))
    if duration > max_min * 60:
        raise ValueError(f"El audio dura {duration / 60:.1f} min; este servidor analiza hasta {max_min:g} min (por memoria). Sube un tramo más corto.")
    if duration < 12:
        raise ValueError("El audio es demasiado corto para analizarlo (mínimo ~12 s).")
    audio_sha = hashlib.sha256((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes()).hexdigest()

    y_harm, y_perc = _hpss_chunked(y, sr)

    # ---- tempo y beats
    step("tempo", 0.25)
    onset_env = librosa.onset.onset_strength(y=y_perc, sr=sr, hop_length=HOP)
    del y_perc
    tempo, beat_frames = _track_beats(onset_env, sr, HOP, start_bpm=bpm_hint or 110, tightness=120)
    beat_frames = np.asarray(beat_frames, dtype=int)
    if len(beat_frames) < 16:
        raise ValueError("No se detectó un pulso estable (muy pocos beats).")
    # BPM preciso: pendiente de una recta ajustada a todos los beats (los frames están cuantizados)
    t_beats = librosa.frames_to_time(beat_frames, sr=sr, hop_length=HOP)
    slope = float(np.polyfit(np.arange(len(t_beats)), t_beats, 1)[0])
    bpm_pulse = 60.0 / slope
    jitter = float(np.std(np.diff(t_beats)) / np.mean(np.diff(t_beats)))
    if jitter > 0.12:
        warnings.append("El tempo no es muy estable; revisa el BPM.")

    # el rastreador puede engancharse a la corchea (p. ej. hi-hats en contratiempo):
    # se desplaza la rejilla (hasta medio pulso) a donde caen los graves (bombo/bajo)
    sos_low = scipy.signal.butter(4, 200, "low", fs=sr, output="sos")
    low_env = librosa.onset.onset_strength(y=scipy.signal.sosfiltfilt(sos_low, y).astype(np.float32), sr=sr, hop_length=HOP)
    beat_frames = _refine_phase(beat_frames, low_env)
    t_beats = librosa.frames_to_time(beat_frames, sr=sr, hop_length=HOP)

    # el rastreador suele perderse los primeros beats: se extrapola hacia atrás
    # mientras haya señal, para no perder el primer compás
    rms = _rms(y)
    med_rms = float(np.median(rms[rms > 0])) if (rms > 0).any() else 0.0
    gap_f = int(round(np.median(np.diff(beat_frames))))
    front, f = [], int(beat_frames[0]) - gap_f
    while f >= -int(0.55 * gap_f):
        ff = max(f, 0)
        if rms[ff:ff + gap_f].mean() < 0.5 * med_rms:
            break
        front.append(ff)
        f -= gap_f
    back, f = [], int(beat_frames[-1]) + gap_f
    while f + gap_f <= len(rms):
        if rms[f:f + gap_f].mean() < 0.5 * med_rms:
            break
        back.append(f)
        f += gap_f
    beat_frames = np.array(sorted(set(front)) + [int(v) for v in beat_frames] + back, dtype=int)

    # ¿el pulso es la negra o la corchea? Los charts rara vez superan ~150 pulsos/min:
    # por encima, se usa medio tiempo (el usuario puede forzar `tempo_scale`).
    if tempo_scale is None:
        tempo_scale = 0.5 if bpm_pulse > 150 else (2.0 if bpm_pulse < 55 else 1.0)
    bpm = bpm_pulse * tempo_scale
    alt = bpm * 2 if bpm * 2 <= 200 else bpm / 2
    if tempo_scale != 1.0:
        warnings.append(f"Pulso ajustado a {round(bpm)} BPM (el motor detectó {round(bpm_pulse)}); si no suena bien, prueba la alternativa {round(alt)}.")

    # ---- características por beat
    step("features", 0.40)
    tuning = float(librosa.estimate_tuning(y=y_harm, sr=sr))
    chroma = librosa.feature.chroma_cqt(y=y_harm, sr=sr, hop_length=HOP, tuning=tuning)
    n_frames = chroma.shape[1]
    # cromagrama del bajo (graves, C1–B3): dice qué nota toca el bajo en cada beat
    sos_bass = scipy.signal.butter(4, 300, "low", fs=sr, output="sos")
    bass_c = librosa.feature.chroma_cqt(
        y=scipy.signal.sosfiltfilt(sos_bass, y_harm).astype(np.float32), sr=sr, hop_length=HOP, tuning=tuning,
        fmin=librosa.note_to_hz("C1"), n_octaves=3, norm=None,
    )
    beat_frames = beat_frames[beat_frames < n_frames - 1]
    def around(env, frames):
        out = []
        for fr in frames:
            a, b = max(0, fr - 1), min(len(env), fr + 3)
            out.append(env[a:b].max())
        return np.array(out)

    def pulse_features(frames):
        gap = int(np.median(np.diff(frames)))
        bnds = np.append(frames, min(n_frames, frames[-1] + gap))
        cb_raw_ = _beat_sync(chroma, bnds)
        cb_ = librosa.util.normalize(cb_raw_, norm=2, axis=0)
        harm = np.zeros(cb_.shape[1])
        harm[1:] = 1.0 - np.sum(cb_[:, 1:] * cb_[:, :-1], axis=0)
        ev = _z(harm) + 0.7 * _z(around(low_env, frames)) + 0.4 * _z(around(onset_env, frames))
        return bnds, cb_raw_, cb_, ev

    def fold(ev, m):
        prof_ = np.array([ev[p::m].mean() for p in range(m)])
        return prof_, prof_.var() * (len(ev) / m) / (ev.var() + 1e-9)

    # ---- compás (3 o 4 tiempos) y primer tiempo fuerte
    step("meter", 0.52)
    if tempo_scale == 0.5:
        candidates = [beat_frames[par::2] for par in (0, 1)]
    elif tempo_scale == 2.0:
        mid = (beat_frames[:-1] + beat_frames[1:]) // 2
        candidates = [np.sort(np.concatenate([beat_frames, mid]))]
    else:
        candidates = [beat_frames]
    best = None
    for frames in candidates:
        bnds_, cb_raw_, cb_, ev_ = pulse_features(frames)
        prof3, f3 = fold(ev_, 3)
        prof4, f4 = fold(ev_, 4)
        score = max(f3, f4)
        if best is None or score > best[0]:
            best = (score, frames, bnds_, cb_raw_, cb_, ev_, prof3, f3, prof4, f4)
    _, beat_frames, bounds, cb_raw, cb, evidence, prof3, f3, prof4, f4 = best
    n_b = len(evidence)
    if meter_hint in (3, 4):
        beats_per_bar = meter_hint
    else:
        beats_per_bar = 3 if f3 > 1.25 * f4 else 4
    prof = prof3 if beats_per_bar == 3 else prof4
    phase = int(np.argmax(prof))
    meter_conf = float(min(1.0, max(f3, f4) / (f3 + f4 + 1e-9) * 2 - 0.2))
    if abs(f3 - f4) / (f3 + f4 + 1e-9) < 0.15:
        warnings.append("El compás (3/4 vs 4/4) es ambiguo; confírmalo.")

    usable = n_b - phase
    n_bars = usable // beats_per_bar
    if n_bars < 4:
        raise ValueError("Muy pocos compases completos detectados.")
    idx = np.arange(phase, phase + n_bars * beats_per_bar)

    # ---- tonalidad global
    step("key", 0.62)
    weights = cb_raw[:, idx].sum(axis=0)
    chroma_mean = (cb_raw[:, idx] * (weights / (weights.sum() + 1e-9))).sum(axis=1)
    key = estimate_key(chroma_mean)
    key_pc = key["key_pc"]
    if key["margin"] < 0.05:
        warnings.append("La tonalidad es ambigua (mayor/menor o cercana); revísala.")

    # ---- acordes
    step("chords", 0.72)
    bass_raw = _beat_sync(bass_c, bounds)[:, idx]
    tot = bass_raw.sum(axis=0, keepdims=True)
    bass_d = np.where(tot > 1e-6 * max(1.0, float(tot.max())), bass_raw / np.maximum(tot, 1e-12), 1.0 / 12)
    cos, score_m = _score_matrix(cb[:, idx], key_pc, bass_d)
    states_free, conf_free = _decode(cos, score_m, BASE_IDX)   # solo audio
    states, conf = states_free, conf_free
    disp: dict = {}
    ref_meta = None
    if reference and reference.strip():
        ref = parse_reference(reference)
        if not ref["vocab"]:
            warnings.append("No se reconocieron acordes en la cifra de referencia; se analizó solo con el audio.")
        else:
            tonic = tonic_guess(ref)
            t0 = (key["tonic_pc"] - tonic) % 12 if tonic is not None else None
            best_t = None
            for t in range(12):   # la cifra puede estar en otro tono (capo / versión simplificada)
                allowed = {((r + t) % 12, sf) for (r, sf) in ref["vocab"]}
                grams = {(((a_[0] + t) % 12, a_[1]), ((b_[0] + t) % 12, b_[1])) for (a_, b_) in ref["bigrams"]}
                st_, cf_, obj = _chord_states_ref(cos, score_m, allowed, grams)
                fit = obj + (0.01 if t == t0 else 0.0)   # puntaje con la penalización incluida
                if best_t is None or fit > best_t[0]:
                    best_t = (fit, t, st_, cf_)
            _, t_ref, states, conf = best_t
            disp = {((r + t_ref) % 12, sf): sx for (r, sf), sx in ref["display"].items()}
            vocab_t = {((r + t_ref) % 12, sf) for (r, sf) in ref["vocab"]}
            # ¿la cifra es de ESTA canción? qué parte de lo que se oye (solo audio) está en su vocabulario…
            heard = [(TEMPLATE_NAMES[s_][0], TEMPLATE_NAMES[s_][1]) for s_ in states_free]
            roots_ref = {r for (r, _) in vocab_t}
            in_ref = float(np.mean([h[0] in roots_ref for h in heard]))
            # …y qué parte de los acordes de la cifra aparece de verdad en el audio
            roots_heard = {r for (r, _), n_ in zip(heard, range(len(heard))) if sum(1 for h in heard if h[0] == r) >= 2 * beats_per_bar}
            ref_heard = float(np.mean([r in roots_heard for r in roots_ref]))
            ref_meta = {
                "used": True,
                "transpose": int(t_ref),
                "distinct_chords": len(ref["vocab"]),
                "chord_lines": len(ref["lines"]),
                "audio_in_ref_pct": round(100 * in_ref, 1),
                "ref_in_audio_pct": round(100 * ref_heard, 1),
            }

    # ---- secciones y cambios de tonalidad
    step("sections", 0.84)
    mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13, hop_length=HOP)
    mb = _beat_sync(mfcc, bounds)[:, idx]
    mb = (mb - mb.mean(axis=1, keepdims=True)) / (mb.std(axis=1, keepdims=True) + 1e-9)
    bars_chroma = cb[:, idx].reshape(12, n_bars, beats_per_bar).mean(axis=2).T
    bars_mfcc = mb.reshape(mb.shape[0], n_bars, beats_per_bar).mean(axis=2).T
    bar_feats = np.hstack([bars_chroma * 3.0, bars_mfcc * 0.35])
    starts = _sections(bar_feats)
    # afinar cada límite (±2 compases) donde el "escalón" entre las 4 compases previos y los 4 siguientes es mayor
    def step_at(k: int) -> float:
        k = min(max(k, 1), n_bars - 1)
        lo, hi = max(0, k - 4), min(n_bars, k + 4)
        return float(np.linalg.norm(bar_feats[k:hi].mean(axis=0) - bar_feats[lo:k].mean(axis=0)))

    # las frases suelen empezar cada 4 compases: leve preferencia por esa cuadrícula
    def score(k: int) -> float:
        return step_at(k) * (1.5 if k % 4 == 0 else 1.0)

    starts = [0] + sorted({max(1, min(n_bars - 1, max(range(b - 2, b + 3), key=score))) for b in starts[1:]})

    sec_labels = _section_labels(bar_feats, starts, n_bars)
    seg_ranges = list(zip(starts, starts[1:] + [n_bars]))
    seg_keys = []
    for a, b in seg_ranges:
        if b - a >= 6:
            seg_keys.append(estimate_key(bars_chroma[a:b].mean(axis=0)))
        else:
            seg_keys.append(None)
    # la tonalidad del chart es la de la primera sección (si es fiable); luego solo se marcan cambios
    first = seg_keys[0]
    if first and first["r"] >= 0.6 and first["key_pc"] != key_pc:
        key, key_pc = first, first["key_pc"]
    bar_key_pc = np.full(n_bars, key_pc)
    key_changes = {}
    cur = key_pc
    for si, ((a_, b_), sk) in enumerate(zip(seg_ranges, seg_keys)):
        if sk and sk["key_pc"] != cur and sk["margin"] >= 0.10 and sk["r"] >= 0.75 and b_ - a_ >= 8:
            # un cambio real persiste: o es la última sección, o la siguiente confirma la misma tonalidad
            nxt = seg_keys[si + 1] if si + 1 < len(seg_keys) else None
            if si + 1 == len(seg_keys) or nxt is None or nxt["key_pc"] == sk["key_pc"]:
                cur = sk["key_pc"]
                key_changes[a_] = cur
        bar_key_pc[a_:b_] = cur

    # ---- compases
    step("bars", 0.93)
    states = _push_fix(states, beats_per_bar)
    states_free = _push_fix(states_free, beats_per_bar)
    cb_idx_states = states.reshape(n_bars, beats_per_bar)
    cb_idx_conf = conf.reshape(n_bars, beats_per_bar)
    free_states = states_free.reshape(n_bars, beats_per_bar)
    bars = []
    prev_seq: Optional[tuple] = None
    half = beats_per_bar // 2 if beats_per_bar == 4 else 1

    def major(seg):
        vals, counts = np.unique(seg, return_counts=True)
        return int(vals[np.argmax(counts)])

    def seq_of(row):
        if beats_per_bar == 3:   # en 3/4 un cambio a mitad de compás es raro y poco fiable
            first = second = major(row)
        else:
            first, second = major(row[:half]), major(row[half:])
        return (first,) if first == second else (first, second)

    n_ok = n_guided = 0
    for i in range(n_bars):
        cf = cb_idx_conf[i]
        kp = int(bar_key_pc[i])
        seq = seq_of(cb_idx_states[i])
        chords = [_chord_label(s_, kp, disp) for s_ in seq]
        bar = {}
        if seq != prev_seq or i == 0:
            bar["c"] = " ".join(chords)
        prev_seq = seq
        if i in starts:
            bar["m"] = sec_labels[starts.index(i)]
        if i in key_changes:
            bar["k"] = MAJOR_KEY_NAMES[key_changes[i]]
            bar["dbl"] = True
        bar["q"] = round(float(np.clip((cf.mean() - 0.55) / 0.40, 0, 1)), 2)
        if ref_meta:
            fseq = seq_of(free_states[i])
            r_roots = [TEMPLATE_NAMES[s_][0] for s_ in seq]
            f_roots = [TEMPLATE_NAMES[s_][0] for s_ in fseq]
            if r_roots[0] == f_roots[0] and r_roots[-1] == f_roots[-1]:
                bar["v"] = 1                      # audio y cifra coinciden
                n_ok += 1
            else:
                bar["v"] = 2                      # lo decidió la cifra; el audio solo decía otra cosa
                bar["u"] = " ".join(_chord_label(s_, kp) for s_ in fseq)
                n_guided += 1
        bars.append(bar)
    bars[-1]["fin"] = True

    beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=HOP)
    bar_times = [round(float(beat_times[phase + i * beats_per_bar]), 2) for i in range(n_bars)]

    if ref_meta:
        ref_meta["verified"] = n_ok
        ref_meta["guided"] = n_guided
        ref_meta["agree_pct"] = round(100.0 * n_ok / n_bars, 1)
        if ref_meta["audio_in_ref_pct"] < 80 or ref_meta["ref_in_audio_pct"] < 60:
            ref_meta["match"] = "dudosa"
            warnings.append(
                f"La cifra de referencia parece de otra canción o versión: solo {ref_meta['audio_in_ref_pct']:.0f} % de lo que se oye "
                f"está entre sus acordes y {ref_meta['ref_in_audio_pct']:.0f} % de sus acordes suena en el audio. Revísala.")
        else:
            ref_meta["match"] = "buena"

    if np.mean([b["q"] for b in bars]) < 0.45:
        warnings.append("Confianza baja en los acordes: audio muy denso o con poca armonía clara.")

    step("done", 1.0)
    return {
        "title": title or _pretty_title(path),
        "key": MAJOR_KEY_NAMES[key_pc],
        "time": f"{beats_per_bar}/4",
        "bpm": int(round(bpm)),
        "bars": bars,
        "meta": {
            "engine": f"yren-engine {ENGINE_VERSION}",
            "duration_sec": round(duration, 1),
            "file_sha256": file_sha,
            "audio_sha256": audio_sha,
            "bpm_exact": round(bpm, 2),
            "bpm_alt": int(round(alt)),
            "tonic": f"{_pc_names(key_pc)[key['tonic_pc']]}{'m' if key['mode'] == 'minor' else ''}",
            "mode": key["mode"],
            "key_confidence": round(float(np.clip(key["margin"] / 0.15, 0, 1)), 2),
            "meter_confidence": round(max(0.0, meter_conf), 2),
            "tuning_cents": round(tuning * 100, 1),
            "sections": [{"start_bar": s + 1, "label": sec_labels[k]} for k, s in enumerate(starts)],
            "first_bar_sec": bar_times[0],
            "bar_times": bar_times,
            "warnings": warnings,
            **({"reference": ref_meta} if ref_meta else {}),
        },
    }
