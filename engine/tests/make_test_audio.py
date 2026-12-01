"""Genera canciones sintéticas con respuesta conocida (BPM, compás, tono, acordes, secciones)
para medir la precisión del motor. No son música real: son una prueba de humo con verdad conocida.
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 22050
rng = np.random.default_rng(7)
NOTE = {"C": 0, "C#": 1, "Db": 1, "D": 2, "Eb": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "Ab": 8, "A": 9, "Bb": 10, "B": 11}
IVS = {"": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10], "maj7": [0, 4, 7, 11], "m7": [0, 3, 7, 10]}


def midi_to_hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def tone(freq, dur, harmonics=(1, .5, .33, .25), attack=0.02, release=0.04):
    t = np.arange(int(dur * SR)) / SR
    y = sum(w * np.sin(2 * np.pi * freq * (i + 1) * t) for i, w in enumerate(harmonics))
    env = np.minimum(1, t / attack) * np.minimum(1, (dur - t) / release).clip(0)
    return y * env


def add(buf, sig, start):
    a = int(start * SR)
    b = min(len(buf), a + len(sig))
    if a < len(buf):
        buf[a:b] += sig[: b - a]


def kick(dur=0.16):
    t = np.arange(int(dur * SR)) / SR
    f = 50 + 90 * np.exp(-t * 40)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 22)


def snare(dur=0.12):
    t = np.arange(int(dur * SR)) / SR
    n = rng.standard_normal(len(t))
    return n * np.exp(-t * 35) * 0.5


def hat(dur=0.03):
    t = np.arange(int(dur * SR)) / SR
    n = np.diff(rng.standard_normal(len(t) + 1))
    return n * np.exp(-t * 120) * 0.25


def chord_pcs(root, suffix):
    r = NOTE[root]
    return [(r + iv) % 12 for iv in IVS[suffix]], r


def parse(sym):
    root = sym[:2] if len(sym) > 1 and sym[1] in "b#" else sym[0]
    return root, sym[len(root):]


def render(name, bpm, beats_per_bar, sections, outdir, drift=0.0, melody=False, noise=0.0, dense=False):
    """sections: lista de dicts {bars:[[chord,...],...], texture:int}; cada compás es una lista de 1 o 2 acordes."""
    beat0 = 60.0 / bpm
    n_bars = sum(len(s["bars"]) for s in sections)
    buf = np.zeros(int((n_bars * beat0 * beats_per_bar * (1 + abs(drift)) + 2.0) * SR))
    t_acc = 0.0
    truth_bars, starts, bi = [], [], 0
    for sec in sections:
        starts.append(bi)
        for chords in sec["bars"]:
            truth_bars.append(chords)
            beat = beat0 * (1 + drift * np.sin(bi / 7.0))  # deriva de tempo lenta
            bar_len = beat * beats_per_bar
            t0 = t_acc
            t_acc += bar_len
            seg = bar_len / len(chords)
            for ci, sym in enumerate(chords):
                root, suffix = parse(sym)
                pcs, r = chord_pcs(root, suffix)
                st = t0 + ci * seg
                pad_pcs = list(pcs) + ([(r + 2) % 12] if dense else [])   # novena añadida: no cambia el acorde
                tail = 0.9 * beat if dense else 0.0                       # cola tipo reverb: invade el acorde siguiente
                for pc in pad_pcs:  # pad: tercera octava / cuarta
                    midi = 48 + ((pc - 0) % 12)
                    w = 0.09 if (dense and pc == (r + 2) % 12 and pc not in pcs) else 0.20
                    add(buf, w * tone(midi_to_hz(midi), seg + tail, release=max(0.04, tail)), st)
                add(buf, 0.45 * tone(midi_to_hz(36 + r % 12), min(seg, beat * 1.5), harmonics=(1, .4)), st)  # bajo
                if dense and seg >= 2 * beat:  # bajo con quinta en la segunda mitad (línea de bajo, no solo fundamental)
                    add(buf, 0.40 * tone(midi_to_hz(36 + (r + 7) % 12), beat, harmonics=(1, .4)), st + 2 * beat)
                if sec["texture"] >= 1:  # arpegio agudo
                    steps = int(round(seg / (beat / 2)))
                    for k in range(steps):
                        pc = pcs[k % len(pcs)]
                        add(buf, 0.10 * tone(midi_to_hz(72 + pc), beat / 2 * 0.9, harmonics=(1, .3)), st + k * beat / 2)
            if melody:  # melodía con notas ajenas al acorde, fuerte, como una voz
                scale = [0, 2, 4, 5, 7, 9, 11]
                for k in range(beats_per_bar * 2):
                    if rng.random() < 0.8:
                        n = 67 + scale[int(rng.integers(0, 7))]
                        add(buf, (0.5 if dense else 0.35) * tone(midi_to_hz(n), beat * (0.9 if dense else 0.45), harmonics=(1, .5, .2)), t0 + k * beat / 2)
            for b in range(beats_per_bar):
                tb = t0 + b * beat
                if b == 0 or (beats_per_bar == 4 and b == 2):
                    add(buf, 0.9 * kick(), tb)
                if beats_per_bar == 4 and b in (1, 3):
                    add(buf, 0.5 * snare(), tb)
                add(buf, hat(), tb)
                add(buf, hat(), tb + beat / 2)
                if sec["texture"] >= 1:
                    add(buf, 0.6 * hat(), tb + beat / 4)
            bi += 1
    if noise:
        buf += noise * rng.standard_normal(len(buf))
    buf = buf[: int((t_acc + 1.0) * SR)]
    buf /= np.abs(buf).max() * 1.1
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    sf.write(out / f"{name}.wav", buf, SR)
    first_root, _ = parse(sections[0]["bars"][0][0])
    return {"name": name, "bpm": bpm, "meter": beats_per_bar, "bars": truth_bars, "starts": starts}


def hard_defs():
    A = [["C"], ["Am"], ["F"], ["G"]] * 4
    B = [["F"], ["G"], ["Em"], ["Am"]] * 4
    return [("pop_dificil_melodia_deriva_ruido", 96, 4, [{"bars": A, "texture": 0}, {"bars": B, "texture": 1}, {"bars": A, "texture": 0}])]


def dense_defs():
    L = lambda ch, n: [[c] for c in ch] * n
    g = [{"bars": L(["G", "Am7", "F", "C"], 4), "texture": 0}, {"bars": L(["F", "C", "G", "Am7"], 4), "texture": 1}, {"bars": L(["G", "Am7", "F", "C"], 4), "texture": 1}]
    e = [{"bars": L(["E", "C#m", "A", "B"], 4), "texture": 0}, {"bars": L(["A", "E", "B", "C#m"], 4), "texture": 1}, {"bars": L(["E", "C#m", "A", "B"], 4), "texture": 1}]
    return [("denso_C_G-Am7-F-C", 110, 4, g), ("denso_E_I-vi-IV-V", 93, 4, e)]


def song_defs():
    A = [["C"], ["Am"], ["F"], ["G"]] * 4
    B = [["F"], ["G"], ["Em"], ["Am"]] * 4
    pop = [{"bars": A, "texture": 0}, {"bars": B, "texture": 1}, {"bars": A, "texture": 0}]
    waltz = [{"bars": ([["G"], ["Em"], ["C"], ["D7"]]) * 6, "texture": 0}]
    mod_a = [["C"], ["Am"], ["F"], ["G"]] * 4
    mod_b = [["D"], ["Bm"], ["G"], ["A"]] * 4
    mod = [{"bars": mod_a, "texture": 0}, {"bars": mod_b, "texture": 1}]
    jazz = [{"bars": ([["Cmaj7"], ["Am7"], ["Dm7", "G7"], ["Cmaj7"]]) * 6, "texture": 0}]
    return [
        ("pop_C_4-4", 92, 4, pop),
        ("vals_G_3-4", 120, 3, waltz),
        ("modulacion_C-D", 100, 4, mod),
        ("sietes_C_4-4", 80, 4, jazz),
    ]


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "tests/audio"
    truth = [render(n, bpm, m, secs, out) for n, bpm, m, secs in song_defs()]
    # variante: 2 s de silencio al inicio (no múltiplo del beat) y cola de silencio
    pop = next(x for x in truth if x["name"] == "pop_C_4-4")
    y, sr = sf.read(Path(out, "pop_C_4-4.wav"))
    sf.write(Path(out, "pop_C_silencio.wav"), np.r_[np.zeros(int(2.0 * sr)), y, np.zeros(int(3 * sr))], sr)
    truth.append({**pop, "name": "pop_C_silencio"})
    for n, bpm, m, secs in hard_defs():
        truth.append(render(n, bpm, m, secs, out, drift=0.03, melody=True, noise=0.02))
    for n, bpm, m, secs in dense_defs():
        truth.append(render(n, bpm, m, secs, out, melody=True, noise=0.015, dense=True))
    Path(out, "truth.json").write_text(json.dumps(truth, indent=1))
    print("ok", [t["name"] for t in truth])
