"""Compara las fundamentales del motor con un bucle de referencia (p. ej. C-G-Am-F a 2 compases cada uno).
Uso: python tests/compare_loop.py chart_motor.json "C,C,G,G,A,A,F,F" 17 88
Busca el mejor desfase del bucle (la numeración de compases del motor puede estar corrida) y da el porcentaje de acierto."""
import json, sys
import numpy as np

c = json.load(open(sys.argv[1]))
loop = sys.argv[2].split(",")
a, b = int(sys.argv[3]), int(sys.argv[4])
root = lambda x: x[:2] if len(x) > 1 and x[1] in "#b" else x[0]
cur, got = None, []
for bar in c["bars"]:
    if "c" in bar:
        cur = root(bar["c"].split()[0])
    got.append(cur)
res = sorted(((np.mean([got[i] == loop[(i + o) % len(loop)] for i in range(a - 1, b)]), o) for o in range(len(loop))), reverse=True)
print(f"mejor desfase {res[0][1]} -> acierto {res[0][0]:.0%} en compases {a}-{b}")
