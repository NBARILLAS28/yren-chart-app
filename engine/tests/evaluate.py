"""Corre el motor sobre las canciones sintéticas y compara con la verdad conocida."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yren_engine import analyze  # noqa: E402

NOTE = {"C": 0, "Db": 1, "C#": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}


def split(sym):
    root = sym[:2] if len(sym) > 1 and sym[1] in "b#" else sym[0]
    return NOTE[root], sym[len(root):]


def expand(bars):
    """Convierte 'sin c = continúa' en una lista de listas de acordes por compás."""
    out, prev = [], None
    for b in bars:
        if "c" in b:
            prev = b["c"].split()
        out.append(prev)
    return out


def main(audio_dir, only=None):
    truth = json.loads(Path(audio_dir, "truth.json").read_text())
    rows = []
    for t in truth:
        if only and only not in t["name"]:
            continue
        wav = Path(audio_dir, t["name"] + ".wav")
        t0 = time.time()
        res = analyze(str(wav))
        dt = time.time() - t0
        got = expand(res["bars"])
        want = t["bars"]
        n = min(len(got), len(want))
        # primer acorde de cada compás: raíz+calidad exactas y solo raíz
        exact = root_ok = 0
        for g, w in zip(got[:n], want[:n]):
            gr, gq = split(g[0]); wr, wq = split(w[0])
            root_ok += gr == wr
            exact += (gr == wr and gq == wq)
        starts = [int(s["start_bar"]) - 1 for s in res["meta"]["sections"]]
        sec_ok = all(any(abs(s - ts) <= 1 for s in starts) for ts in t["starts"])
        extra = [s for s in starts if not any(abs(s - ts) <= 1 for ts in t["starts"])]
        keych = [(i + 1, b["k"]) for i, b in enumerate(res["bars"]) if "k" in b]
        r = {
            "song": t["name"], "secs": round(dt, 1),
            "bpm": f"{res['bpm']} (real {t['bpm']}, alt {res['meta']['bpm_alt']})",
            "meter": f"{res['time']} (real {t['meter']}/4)",
            "key": f"{res['key']} tónica {res['meta']['tonic']} conf {res['meta']['key_confidence']}",
            "bars": f"{len(got)} (real {len(want)})",
            "chord_root": f"{root_ok}/{n}", "chord_exact": f"{exact}/{n}",
            "sections": f"{starts} (real {t['starts']}) ok={sec_ok} extra={extra}",
            "key_changes": keych, "warnings": res["meta"]["warnings"],
        }
        rows.append(r)
        print(json.dumps(r, ensure_ascii=False, indent=1), flush=True)
        Path(audio_dir, t["name"] + ".chart.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    return rows


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
