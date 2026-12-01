"""Pruebas del lector de cifras de referencia:  python tests/test_reference.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yren_engine.reference import parse_chord, parse_reference  # noqa: E402

CASES = {  # simbolo -> (raiz, calidad de plantilla)
    "C": (0, ""), "Am": (9, "m"), "Am7": (9, "m7"), "Am9": (9, "m7"), "Em11": (4, "m7"), "Cmaj9": (0, "maj7"),
    "Gmaj7": (7, "maj7"), "G7M": (7, "maj7"), "G7M(9)": (7, "maj7"), "CM7": (0, "maj7"), "D7": (2, "7"), "D9": (2, "7"),
    "D7(sus4)": (2, "7"), "D4": (2, "sus4"), "Dsus4": (2, "sus4"), "Dsus2": (2, "sus2"), "Bb°7": (10, "dim"),
    "F#m7(b5)": (6, "m7b5"), "Fm7b5": (5, "m7b5"), "Cadd9": (0, ""), "C(add9)": (0, ""), "C6": (0, ""), "Gm6": (7, "m"),
    "G/B": (7, ""), "Gmaj9/B": (7, "maj7"), "D/F#": (2, ""), "Eb": (3, ""), "A#m": (10, "m"), "C5+": (0, ""), "Cm7M": (0, "m7"),
}
BAD = ["Hola", "Dame", "Tom:", "Intro", "H", "Cx", "Am/", "G/H"]

def main():
    bad = 0
    for sym, (root, tpl) in CASES.items():
        c = parse_chord(sym)
        got = (c["root"], c["template"]) if c else None
        if got != (root, tpl):
            bad += 1
            print("FALLA", sym, got, "esperado", (root, tpl))
    for sym in BAD:
        if parse_chord(sym):
            bad += 1
            print("FALLA: no debia ser acorde:", sym)
    text = """Hosanna (cifra de prueba)
Tom: G
Capotraste na 2ª casa

[Intro] G  D/F#  Em7  C

   G              D/F#
la la la la la la la
   Em7            C
la la la la la la la

[Refrão]  C   G/B   Am7   D4  D
(2x)  |  G  |  D  |  Em  C
Dame tu mano
"""
    r = parse_reference(text)
    chords = [c["sym"] for ln in r["lines"] for c in ln]
    want = "G D/F# Em7 C G D/F# Em7 C C G/B Am7 D4 D G D Em C".split()
    if chords != want:
        bad += 1
        print("FALLA parse_reference:\n", chords, "\n", want)
    print("OK" if not bad else f"{bad} fallas")
    return bad

if __name__ == "__main__":
    sys.exit(1 if main() else 0)
