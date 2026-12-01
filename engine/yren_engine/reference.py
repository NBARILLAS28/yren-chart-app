"""Lectura de una cifra de referencia (p. ej. copiada de CifraClub, LaCuerda, AcordesWeb).

Solo se extraen SIMBOLOS DE ACORDE: las lineas de letra se descartan y nunca se guardan.
El resultado se usa como vocabulario: el motor solo "oye" los acordes que la cifra dice que
existen en la cancion (con una penalizacion suave para los demas) y verifica contra el audio.
"""
import re
from collections import Counter
from typing import Optional

NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SOLFEGE = {"DO": "C", "RE": "D", "MI": "E", "FA": "F", "SOL": "G", "LA": "A", "SI": "B"}

_ROOT = re.compile(r"^([A-G])([#b♯♭]?)(.*)$")
_REST_OK = re.compile(r"^(?:maj|min|dim|aug|sus|add|no|M|m|\+|-|°|º|ø|Δ|[#b♯♭]?\d+|\([^()]*\))*$")
_IGNORE = re.compile(r"^(?:\||\|\||-|–|—|/|\\|%|x\d+|\d+x|\(x?\d+x?\)|N\.?C\.?|\.{2,}|:|;|\*)$", re.I)

# calidades "de plantilla" que el motor sabe oir
BASE_SUFFIXES = ("", "m", "7", "maj7", "m7")
EXTRA_SUFFIXES = ("sus4", "sus2", "dim", "m7b5")


def _norm(s: str) -> str:
    return s.replace("♯", "#").replace("♭", "b")


def classify(rest: str) -> str:
    """Sufijo tal como se escribe -> calidad de plantilla del motor."""
    low = _norm(rest).replace("(", "").replace(")", "")
    minor = bool(re.match(r"^(?:min|m(?!aj)|-)", low))
    if not minor and (re.match(r"^(?:maj|M|Δ)", low) or re.search(r"7M|M7|maj", low)):
        return "maj7"            # 7M, M7, maj7, maj9 (notación brasileña incluida)
    if re.match(r"^4(?!\d)", low):
        return "sus4"            # D4 = Dsus4 en CifraClub
    if "m7b5" in low or "ø" in low or "min7b5" in low:
        return "m7b5"
    if "dim" in low or low[:1] in ("°", "º"):
        return "dim"
    if low.startswith("sus2"):
        return "sus2"
    if low.startswith("sus"):
        return "sus4"
    if minor:
        ext = re.sub(r"add\d+", "", low)
        return "m7" if re.search(r"(?<![#b])(?:7|9|11|13)", ext) else "m"
    if re.match(r"^(?:7|9|11|13)", low):
        return "7"
    return ""


def parse_chord(tok: str) -> Optional[dict]:
    tok = _norm(tok.strip())
    main, slash, bass = tok.partition("/")
    if slash and not bass:
        return None
    m = _ROOT.match(main)
    if not m:
        return None
    letter, acc, rest = m.groups()
    if not _REST_OK.match(rest):
        return None
    pc = NAMES[letter] + (1 if acc == "#" else -1 if acc == "b" else 0)
    bass_pc = None
    if bass:
        bm = re.match(r"^([A-G])([#b]?)$", bass)
        if not bm:
            return None
        bass_pc = (NAMES[bm.group(1)] + (1 if bm.group(2) == "#" else -1 if bm.group(2) == "b" else 0)) % 12
    return {"root": pc % 12, "suffix": rest, "template": classify(rest), "bass": bass_pc, "sym": tok}


def _solfege_to_letters(line: str) -> str:
    def conv(t: str) -> str:
        m = re.match(r"^(DO|RE|MI|FA|SOL|LA|SI)([#b]?)(.*)$", t, re.I)
        if not m:
            return t
        return SOLFEGE[m.group(1).upper()] + m.group(2) + m.group(3)
    return " ".join(conv(t) for t in line.split())


def parse_reference(text: str) -> dict:
    """Devuelve {lines: [[chord,...],...], vocab: Counter[(root, template)], display: {(root, template): suffix}}."""
    text = (text or "")[:20000]
    lines = []
    text = re.sub(r"\[[^\]\n]*\]", " ", text)   # etiquetas [Intro] [Coro] en la misma linea
    for raw in text.splitlines():
        toks = [t for t in re.split(r"[\s]+", raw.strip()) if t and not _IGNORE.match(t)]
        if not toks:
            continue
        chords = [parse_chord(t) for t in toks]
        if all(chords):
            lines.append(chords)
    if not lines:  # quiza esta en notacion latina (Do Re Mi...): se reintenta convirtiendo
        for raw in text.splitlines():
            toks = [t for t in _solfege_to_letters(raw.strip()).split() if t and not _IGNORE.match(t)]
            chords = [parse_chord(t) for t in toks]
            if toks and all(chords) and any(re.match(r"^(DO|RE|MI|FA|SOL|LA|SI)", t, re.I) for t in raw.split()):
                if len(toks) >= 2 or any(c["suffix"] for c in chords):
                    lines.append(chords)
    vocab: Counter = Counter()
    disp_votes: dict = {}
    for ln in lines:
        for c in ln:
            key = (c["root"], c["template"])
            vocab[key] += 1
            if c["bass"] is None:  # el nombre mostrado sale de la version sin bajo invertido
                disp_votes.setdefault(key, Counter())[c["suffix"]] += 1
    display = {k: v.most_common(1)[0][0] for k, v in disp_votes.items()}
    # gramatica de la cancion: que acorde sigue a cual (la progresion continua entre lineas)
    bigrams: Counter = Counter()
    prev = None
    for ln in lines:
        for c in ln:
            cur = (c["root"], c["template"])
            if prev is not None and cur != prev:
                bigrams[(prev, cur)] += 1
            prev = cur
    return {"lines": lines, "vocab": vocab, "display": display, "bigrams": bigrams}


def tonic_guess(ref: dict) -> Optional[int]:
    """Tonica probable: ultimo acorde de la ultima linea, o el mas repetido."""
    if not ref["lines"]:
        return None
    last = ref["lines"][-1][-1]
    return last["root"]
