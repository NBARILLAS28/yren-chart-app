import argparse
import json
import sys

from .analyze import analyze


def main():
    ap = argparse.ArgumentParser(prog="yren_engine", description="Analiza una canción y genera el chart JSON de YREN CHART.")
    ap.add_argument("audio", help="archivo de audio (mp3, wav, m4a, flac...)")
    ap.add_argument("-o", "--out", help="archivo JSON de salida (por defecto: imprime en pantalla)")
    ap.add_argument("--title", help="título del chart (por defecto: nombre del archivo)")
    ap.add_argument("--bpm-hint", type=float, help="BPM aproximado si el motor se equivoca de octava")
    ap.add_argument("--meter", type=int, choices=[3, 4], help="forzar 3/4 o 4/4")
    ap.add_argument("--tempo-scale", type=float, choices=[0.5, 1.0, 2.0], help="0.5 = medio tiempo, 2 = doble")
    ap.add_argument("--reference", help="archivo de texto con la cifra de referencia (solo se leen los acordes)")
    a = ap.parse_args()

    def progress(stage, pct):
        print(f"[{int(pct*100):3d}%] {stage}", file=sys.stderr)

    chart = analyze(a.audio, title=a.title, bpm_hint=a.bpm_hint, meter_hint=a.meter, tempo_scale=a.tempo_scale, progress=progress,
                    reference=open(a.reference, encoding="utf-8").read() if a.reference else None)
    text = json.dumps(chart, ensure_ascii=False, indent=2)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
        print(f"Listo: {a.out}", file=sys.stderr)
    else:
        print(text)


main()
