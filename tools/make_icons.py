"""Genera los iconos de la PWA (azul YREN con 3 slashes de lead sheet y barra de compas).
Uso: python tools/make_icons.py"""
from PIL import Image, ImageDraw
import pathlib
out = pathlib.Path(__file__).resolve().parent.parent / "public" / "icons"
BLUE, WHITE = (31, 63, 191), (255, 255, 255)

def draw_icon(size, maskable=False, rounded=True):
    S = size * 4                      # supersampling
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if maskable or not rounded:
        d.rectangle([0, 0, S, S], fill=BLUE)
    else:
        d.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.22), fill=BLUE)
    k = 0.64 if maskable else 0.78    # zona segura
    box = S * k; ox = oy = (S - box) / 2
    # barra de compas izquierda y derecha
    lw = box * 0.055
    top, bot = oy + box * 0.22, oy + box * 0.78
    d.rectangle([ox, top, ox + lw, bot], fill=WHITE)
    d.rectangle([ox + box - lw, top, ox + box, bot], fill=WHITE)
    # tres slashes
    sw = box * 0.075
    for i in range(3):
        cx = ox + box * (0.26 + i * 0.24)
        d.polygon([(cx - box * 0.07, bot - box * 0.06), (cx - box * 0.07 + sw, bot - box * 0.06),
                   (cx + box * 0.07, top + box * 0.06), (cx + box * 0.07 - sw, top + box * 0.06)], fill=WHITE)
    return img.resize((size, size), Image.LANCZOS)

draw_icon(192).save(out / "icon-192.png")
draw_icon(512).save(out / "icon-512.png")
draw_icon(512, maskable=True).save(out / "maskable-512.png")
# iOS aplica sus propias esquinas: fondo completo, sin transparencia
a = draw_icon(180, rounded=False).convert("RGB"); a.save(out / "apple-touch-icon.png")
draw_icon(32).save(out / "favicon-32.png")
print("ok", sorted(p.name for p in out.iterdir()))
