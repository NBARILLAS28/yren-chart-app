"""Construye public/index.html (app de una sola pagina) a partir de src/template.html
y los charts de ejemplo en samples/.   Uso:  python build.py"""
import json, pathlib
root = pathlib.Path(__file__).parent
demo = root / "samples" / "demo"
real = root / "samples" / "real"

defs = [('pop', 'pop_C_4-4', 'Pop en Do (demo)', '3 secciones · 4/4 · 92 BPM'),
        ('vals', 'vals_G_3-4', 'Vals en Sol (demo)', 'Compás de 3/4 · 120 BPM'),
        ('mod', 'modulacion_C-D', 'Modulación Do → Re (demo)', 'Cambia de tonalidad a mitad de la canción'),
        ('sie', 'sietes_C_4-4', 'Acordes con séptima (demo)', 'Cmaj7, Am7, Dm7, G7 · el motor corrige el tempo'),
        ('dif', 'pop_dificil_melodia_deriva_ruido', 'Prueba difícil (demo)', 'Con melodía, ruido y tempo irregular · deja 1 compás por revisar')]
mine = [('joy', 'joy.json', 'Joy to the World Tonight', 'Mi tema · Mi mayor · 110 BPM · 4/4'),
        ('home', 'home.json', 'Home for Christmas', 'Mi tema · Mi mayor · 93 BPM · 4/4'),
        ('audio3', 'audio3.json', 'Te doy gloria · análisis del motor', 'Tu audio (parece ser este tema) · Do · 136 BPM'),
        ('ref', 'te_doy_gloria.referencia.json', 'Te doy gloria · chart de referencia', 'Tu chart (J. Andrés Dobrosky V.) · Do · 140 BPM')]

out = {}
for k, f, title, note in mine:
    ch = json.load(open(real / f, encoding='utf-8')); ch['title'] = title; ch['meta'].pop('bar_times', None)
    out[k] = {'title': title, 'note': note, 'chart': ch, 'mine': True}
for k, f, title, note in defs:
    ch = json.load(open(demo / (f + '.chart.json'), encoding='utf-8')); ch['title'] = title; ch['meta'].pop('bar_times', None)
    out[k] = {'title': title, 'note': note, 'chart': ch}

tpl = (root / 'src' / 'template.html').read_text(encoding='utf-8')
html = tpl.replace('__SAMPLES__', json.dumps(out, ensure_ascii=False, separators=(',', ':')))
(root / 'public' / 'index.html').write_text(html, encoding='utf-8')
print('index.html', len(html), 'bytes')
