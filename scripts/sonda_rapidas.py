"""Prueba 3 (no publica nada): crudo de la EIA y producción industrial de la Fed."""
import urllib.request, re, io
from pypdf import PdfReader
H = {'User-Agent': 'cdb-actuales (cursillodebolsillo.com)'}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=H), timeout=60) as r:
        return r.read(), r.headers.get('Last-Modified')
def limpio(b):
    t = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', b.decode('utf-8', 'replace'), flags=re.S)
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', t))
print('### Crudo: overview.pdf (texto de la página 1)')
b, lm = get('https://ir.eia.gov/wpsr/overview.pdf')
t = re.sub(r'\s+', ' ', PdfReader(io.BytesIO(b)).pages[0].extract_text())
i = t.lower().find('crude oil inventor'); print('   ', t[max(0, i-200):i+700] if i >= 0 else t[:1500])
print('\n### Crudo: enlaces JSON/CSV de la web semanal')
b, _ = get('https://www.eia.gov/petroleum/supply/weekly/')
for h in sorted(set(re.findall(r'href="([^"]+\.(?:json|csv|xls|xlsx|pdf))"', b.decode('utf-8', 'replace'))))[:40]: print('   ', h)
print('\n### Fed G.17 (texto)')
b, lm = get('https://www.federalreserve.gov/releases/g17/current/default.htm'); t = limpio(b)
i = t.find('Industrial production'); print('   ', t[i:i+900])
