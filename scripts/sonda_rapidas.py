"""Prueba 2 (no publica nada): ¿se saca la cifra de cada fuente rápida?"""
import urllib.request, re, io, json
from pypdf import PdfReader
H = {'User-Agent': 'cdb-actuales (cursillodebolsillo.com)'}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=H), timeout=60) as r:
        return r.read(), r.headers.get('Last-Modified')
def texto_html(b):
    t = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', b.decode('utf-8', 'replace'), flags=re.S)
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', t))
def trozo(t, pat, n=500):
    m = re.search(pat, t, re.I)
    print('   ', t[max(0, m.start()-150):m.start()+n] if m else '(no encontrado: %s)' % pat)
def caso(nombre, f):
    print('\n###', nombre)
    try: f()
    except Exception as ex: print('    FALLO', ex)
def gas():
    b, lm = get('https://ir.eia.gov/ngs/wngsr.json'); j = json.loads(b.decode('utf-8-sig'))
    s = j['series'][0]; print('    ', lm, j['release_date'], j['current_week'], s['name'], 'net_change', s['calculated']['net_change'])
def crudo_web():
    b, lm = get('https://www.eia.gov/petroleum/supply/weekly/'); t = texto_html(b)
    trozo(t, r'commercial crude oil inventories'); trozo(t, r'week ending', 200)
def crudo_pdf():
    b, lm = get('https://ir.eia.gov/wpsr/overview.pdf'); print('    ', lm)
    t = re.sub(r'\s+', ' ', ' '.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(b)).pages[:2]))
    trozo(t, r'commercial crude oil inventories')
def ip():
    b, lm = get('https://www.federalreserve.gov/releases/g17/current/default.htm'); print('    ', lm)
    t = texto_html(b); trozo(t, r'Industrial production (rose|fell|increased|decreased|edged|was unchanged)', 400)
def minoristas():
    b, lm = get('https://www.census.gov/retail/marts/www/marts_current.pdf'); print('    ', lm)
    t = re.sub(r'\s+', ' ', PdfReader(io.BytesIO(b)).pages[0].extract_text())
    trozo(t, r'retail and food services sales', 600)
def abs_api():
    for u in ['https://data.api.abs.gov.au/rest/data/ABS,LF,1.0.0/M2.3.1599.20.AUS.M?startPeriod=2026-08&format=jsondata',
              'https://data.api.abs.gov.au/rest/data/ABS,LF/M13.3.1599.20.AUS.M?startPeriod=2026-09']:
        try:
            b, lm = get(u); print('    OK', u[:70], lm, b[:300])
        except Exception as ex: print('    FALLO', u[:70], ex)
def abs_web():
    b, lm = get('https://www.abs.gov.au/statistics/labour/employment-and-unemployment/labour-force-australia/latest-release')
    t = texto_html(b); trozo(t, r'unemployment rate', 400)
for n, f in [('Gas EIA (wngsr.json)', gas), ('Crudo EIA (web semanal)', crudo_web), ('Crudo EIA (overview.pdf)', crudo_pdf),
             ('Producción industrial (Fed G.17)', ip), ('Ventas minoristas (Census PDF)', minoristas),
             ('Australia ABS (API)', abs_api), ('Australia ABS (web)', abs_web)]:
    caso(n, f)
