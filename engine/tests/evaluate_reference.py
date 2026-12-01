"""Compara el motor solo con audio vs. con cifra de referencia (la cifra \"perfecta\" sale de la verdad conocida).
Uso:  python tests/evaluate_reference.py <carpeta con truth.json y los .wav de make_test_audio.py>
"""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1])); sys.path.insert(0,str(Path(__file__).resolve().parent))
D=sys.argv[1]
from yren_engine import analyze
from evaluate import split, expand
truth=json.load(open(D+'/truth.json'))
def score(res,t):
    got=expand(res['bars']); want=t['bars']; n=min(len(got),len(want)); r=e=0
    for g,w in zip(got[:n],want[:n]):
        gr,gq=split(g[0]); wr,wq=split(w[0]); r+=gr==wr; e+=(gr==wr and gq==wq)
    return r,e,n
print(f"{'cancion':26}{'libre raiz | exacto':>24}{'con cifra raiz | exacto':>28}  t  verif/guiados")
T=[0,0,0,0,0]
for t in truth:
    wav=f"{D}/{t['name']}.wav"
    res0=analyze(wav)
    lines=[' '.join(c for b in t['bars'][i:i+4] for c in b) for i in range(0,len(t['bars']),4)]
    res1=analyze(wav, reference='\n'.join(lines))
    a=score(res0,t); b=score(res1,t); m=res1['meta'].get('reference',{})
    T[0]+=a[0];T[1]+=a[1];T[2]+=b[0];T[3]+=b[1];T[4]+=a[2]
    print(f"{t['name']:26}{a[0]:>7}/{a[2]:<4}{a[1]:>5}/{a[2]:<5}{b[0]:>9}/{b[2]:<4}{b[1]:>5}/{b[2]:<5} {m.get('transpose')}  {m.get('verified')}/{m.get('guided')}")
print('TOTAL libre raiz',T[0],'exacto',T[1],' con cifra raiz',T[2],'exacto',T[3],' de',T[4])
