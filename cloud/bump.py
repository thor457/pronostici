"""Aggiorna il numero di versione dell'app in un solo punto (riga 1) e i marcatori
di compatibilità letti dalle versioni del 28-29/11 che avevano la regola di controllo rotta.
Uso: python3 cloud/bump.py"""
import re, time, pathlib
p = pathlib.Path(__file__).resolve().parent.parent / 'index.html'
t = p.read_text(encoding='utf-8')
v = str(int(time.time()))
t = re.sub(r'<script>window\.__BUILT=\d+;</script>', '<script>window.__BUILT=' + v + ';</script>', t, count=1)
OLD = ['1795862108', '1795864619', '1795948150']  # prefissi richiesti dalle versioni rotte
compat = '<!--compat ' + ' '.join('__BUILT=' + o + v for o in OLD) + '-->'
t = re.sub(r'<!--compat [^>]*-->', '', t)
t = re.sub(r'(<script>window\.__BUILT=\d+;</script>)', lambda k: k.group(1) + compat, t, count=1)
for bad in re.findall(r'/__BUILT=\d+\(\\d\+\)/', t):
    raise SystemExit('regola di controllo rotta trovata: ' + bad)
m = re.search(r'__BUILT=(\d+)', t); assert m.group(1) == v, 'il primo marcatore non è la versione'
for o in OLD:
    assert re.search('__BUILT=' + o + r'(\d+)', t).group(1) == v
p.write_text(t, encoding='utf-8')
print('versione', v)
