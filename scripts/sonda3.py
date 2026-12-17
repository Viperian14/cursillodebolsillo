"""Prueba (no publica nada): fuentes originales de los datos que hoy van por FRED o API lentas."""
import urllib.request, re, io, json, os
from pypdf import PdfReader
H = {'User-Agent': 'cdb-actuales (cursillodebolsillo.com)'}
def get(u, data=None, hdr=None):
    h = dict(H); h.update(hdr or {})
    with urllib.request.urlopen(urllib.request.Request(u, data=data, headers=h), timeout=60) as r:
        return r.read(), r.headers.get('Last-Modified'), r.headers.get('Content-Type')
def txt(b, ct):
    if b[:4] == b'%PDF':
        return re.sub(r'\s+', ' ', ' '.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(b)).pages[:2]))
    t = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', b.decode('utf-8', 'replace'), flags=re.S)
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', t))
CASOS = [
 ('Peticiones de paro (DOL PDF)', 'https://www.dol.gov/ui/data.pdf', r'initial claims'),
 ('Peticiones de paro (DOL CSV ar539)', 'https://oui.doleta.gov/unemploy/csv/ar539.csv', None),
 ('Empire State (NY Fed CSV)', 'https://www.newyorkfed.org/medialibrary/media/survey/empire/data/esms_seasonallyadjusted_diffusion.csv', None),
 ('Empire State (NY Fed web)', 'https://www.newyorkfed.org/survey/empire/empiresurvey_overview', r'general business conditions index'),
 ('Fed de Filadelfia (web)', 'https://www.philadelphiafed.org/surveys-and-data/regional-economic-analysis/manufacturing-business-outlook-survey', r'general activity'),
 ('Viviendas (Census PDF)', 'https://www.census.gov/construction/nrc/pdf/newresconst.pdf', r'Building Permits'),
 ('Bienes duraderos (Census PDF)', 'https://www.census.gov/manufacturing/m3/adv/pdf/durgd.pdf', r'New orders for manufactured durable goods'),
 ('Balanza comercial (Census PDF)', 'https://www.census.gov/foreign-trade/Press-Release/current_press_release/ft900.pdf', r'deficit'),
 ('PIB/PCE (BEA web)', 'https://www.bea.gov/data/gdp/gross-domestic-product', r'increased|decreased'),
 ('PCE (BEA web)', 'https://www.bea.gov/data/personal-consumption-expenditures-price-index', r'PCE price index'),
 ('Decisión Fed (RSS)', 'https://www.federalreserve.gov/feeds/press_monetary.xml', r'FOMC'),
 ('Presupuesto (Fiscal Data API)', 'https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/mts/mts_table_1?sort=-record_date&page[size]=2', None),
 ('Australia ABS (web)', 'https://www.abs.gov.au/statistics/labour/employment-and-unemployment/labour-force-australia/latest-release', r'unemployment rate'),
]
for n, u, pat in CASOS:
    try:
        b, lm, ct = get(u); t = txt(b, ct)
        if pat:
            m = re.search(pat, t, re.I); frag = t[max(0, m.start()-100):m.start()+350] if m else '(frase no encontrada) ' + t[:200]
        else:
            frag = t[:350]
        print('\n### OK %s | %s | %d bytes\n    %s' % (n, lm, len(b), frag))
    except Exception as ex:
        print('\n### FALLO %s → %s' % (n, ex))
# BLS API con clave: JOLTS y ECI (¿al momento? es el original)
k = os.environ.get('BLS_KEY', '')
body = json.dumps({'seriesid': ['JTS000000000000000JOL', 'CIU1010000000000I', 'LNS14000000'], 'startyear': '2026', 'endyear': '2026', 'registrationkey': k}).encode()
try:
    b, lm, ct = get('https://api.bls.gov/publicAPI/v2/timeseries/data/', body, {'Content-Type': 'application/json'})
    j = json.loads(b)
    for s in j['Results']['series']:
        print('\n### BLS', s['seriesID'], [(x['year'], x['period'], x['value']) for x in s['data'][:2]])
except Exception as ex:
    print('BLS FALLO', ex)
