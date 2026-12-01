"""Compara la salida del motor con el chart de referencia de "Te doy gloria"
expandido segun la forma tocada en la grabacion.

Uso:  python tests/compare_te_doy_gloria.py /tmp/real/audio3.json

Forma dada por Nery: Intro, Estrofa, Coro x2, Estrofa 2, Coro x2, Puente x4, Coro x2.
Las zonas (compases de la grabacion) salen de leer la salida del motor, no de
una verdad externa; la fase del ciclo de 8 compases (compas 19) se eligio
porque es la que mejor encaja con C-G-Am-F en las 9 frases (ver README).
"""
import json
import sys

REF = "tests/reference/te_doy_gloria.chart.json"

NAMES = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5,
         "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}


def parse(ch):
    """'Am7' -> (9, 'm'); 'Cmaj7' -> (0, ''); 'G/B' -> (7, '') (se ignora el bajo)."""
    ch = ch.split("/")[0]
    root = ch[:2] if len(ch) > 1 and ch[1] in "#b" else ch[:1]
    rest = ch[len(root):]
    q = "m" if rest.startswith("m") and not rest.startswith("maj") else ""
    return NAMES[root], q


def ref_by_section(ref):
    """Acordes por compas de cada seccion del chart (arrastrando el acorde)."""
    cur, per_bar = None, []
    for b in ref["bars"]:
        if b.get("c"):
            cur = b["c"]
        per_bar.append(cur)
    sec = {}
    # compases 1-indexados: A intro 1-4, B verso 5-12, C pre 13-20, D coro 21-28, E puente 29-32
    sec["intro"] = per_bar[0:4]
    sec["verso"] = per_bar[4:12]
    sec["pre"] = per_bar[12:20]
    sec["coro"] = per_bar[20:28]
    sec["puente"] = per_bar[28:32]
    sec["final"] = [per_bar[56]]
    return sec


def engine_bars(a):
    cur, out = None, []
    for b in a["bars"]:
        if "c" in b:
            cur = b["c"]
            ch = cur.split()
        else:
            ch = [cur.split()[-1]]
        cur = ch[-1]
        out.append(ch)
    return out


def main():
    ref = json.load(open(REF))
    a = json.load(open(sys.argv[1]))
    sec = ref_by_section(ref)
    eng = engine_bars(a)
    n = len(eng)

    cyc = sec["coro"]            # C C G G Am Am F F
    assert cyc == sec["verso"], "verso y coro deberian tener los mismos acordes"

    zones = []  # (nombre, desde, hasta, [acorde esperado por compas] | None)
    zones.append(("Intro", 1, 18, ["C"] * 18))
    zones.append(("Estrofas y Coros", 19, 90, [cyc[(i) % 8] for i in range(72)]))
    zones.append(("Puente (F-G-Am-Em)", 91, 114, [sec["puente"][i % 4] for i in range(24)]))
    zones.append(("Pedal sin cambios (sin referencia)", 115, 130, None))
    zones.append(("Coro final x2", 131, 146, [cyc[i % 8] for i in range(16)]))
    zones.append(("Final (C)", 147, min(n, 153), ["C"] * (min(n, 153) - 146)))

    def ok_root(e, x):
        return parse(e)[0] == parse(x)[0]

    def ok_triad(e, x):
        return parse(e) == parse(x)

    def ok_len(e, x):
        # Em sobre bajo C suena como Cmaj7: lo damos por valido solo en modo indulgente
        if x == "Em" and e in ("Cmaj7", "C"):
            return True
        return ok_triad(e, x)

    tot = {"raiz": [0, 0], "triada": [0, 0], "indulgente": [0, 0], "1er acorde": [0, 0]}
    print(f"{'zona':38} {'compases':>9} {'raiz':>6} {'triada':>7} {'indulg.':>8} {'1er ac.':>8}")
    for name, lo, hi, exp in zones:
        if exp is None:
            print(f"{name:38} {lo:>4}-{hi:<4} {'—':>6} {'—':>7} {'—':>8} {'—':>8}")
            continue
        c = {"raiz": 0, "triada": 0, "indulgente": 0, "1er acorde": 0}
        for i, x in enumerate(exp):
            chs = eng[lo - 1 + i]
            c["raiz"] += all(ok_root(e, x) for e in chs)
            c["triada"] += all(ok_triad(e, x) for e in chs)
            c["indulgente"] += all(ok_len(e, x) for e in chs)
            c["1er acorde"] += ok_len(chs[0], x)
        m = len(exp)
        for k in c:
            tot[k][0] += c[k]
            tot[k][1] += m
        print(f"{name:38} {lo:>4}-{hi:<4} {100*c['raiz']/m:5.0f}% {100*c['triada']/m:6.0f}% {100*c['indulgente']/m:7.0f}% {100*c['1er acorde']/m:7.0f}%")
    print("-" * 70)
    for k, (g, t) in tot.items():
        print(f"TOTAL {k:12} {g}/{t} = {100*g/t:.1f}%")
    scored = tot["raiz"][1]
    # sensibilidad a la fase del ciclo de 8 compases (zona 19-90, solo raiz)
    print("fase del ciclo (zona 19-90, raiz):", end=" ")
    for k in (-2, -1, 0, 1, 2):
        g = sum(all(ok_root(e, cyc[(i + k) % 8]) for e in eng[18 + i]) for i in range(72))
        print(f"{k:+d}: {100*g/72:.0f}%", end="  ")
    print()
    print(f"compases evaluados: {scored} de {n} (los {n-scored} restantes son el pedal sin referencia)")


if __name__ == "__main__":
    main()
