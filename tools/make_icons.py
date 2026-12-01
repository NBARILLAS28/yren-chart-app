"""Genera los iconos de la PWA a partir de los SVG de assets/ (requiere rsvg-convert).
Ícono: nota musical + barras ascendentes sobre pentagrama, fondo azul noche.
Uso: python tools/make_icons.py"""
import subprocess, pathlib
root = pathlib.Path(__file__).resolve().parent.parent
a, out = root / "assets", root / "public" / "icons"
def png(svg, name, size):
    subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), str(a / svg), "-o", str(out / name)], check=True)
png("icon.svg", "icon-192.png", 192)
png("icon.svg", "icon-512.png", 512)
png("icon-maskable.svg", "maskable-512.png", 512)
png("icon-full.svg", "apple-touch-icon.png", 180)   # iOS aplica sus propias esquinas
png("icon-favicon.svg", "favicon-32.png", 32)
print("ok", sorted(p.name for p in out.iterdir()))
