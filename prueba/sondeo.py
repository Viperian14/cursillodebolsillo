import json, re, sys, urllib.request, urllib.parse
sys.path.insert(0, 'scripts')
import actualizar_actuales as aa
UA = {'User-Agent': 'cdb-actuales (cursillodebolsillo.com)'}
def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode('utf-8', 'ignore')
def prueba(nombre, fn):
    try:
        print('==', nombre, '→', str(fn())[:700])
    except Exception as ex:
        print('==', nombre, 'ERROR', repr(ex)[:300])
# Eurostat
prueba('EUROSTAT IP m/m', lambda: list(aa.eurostat_serie('sts_inpr_m', {'geo': 'EA20', 'nace_r2': 'B-D', 's_adj': 'SCA', 'unit': 'PCH_PRE', 'sinceTimePeriod': '2026-06'}).items()))
prueba('EUROSTAT IP a/a', lambda: list(aa.eurostat_serie('sts_inpr_m', {'geo': 'EA20', 'nace_r2': 'B-D', 's_adj': 'CA', 'unit': 'PCH_SM', 'sinceTimePeriod': '2026-06'}).items()))
prueba('EUROSTAT ESI', lambda: list(aa.eurostat_serie('ei_bssi_m_r2', {'geo': 'EA20', 'indic': 'BS-ESI-I', 's_adj': 'SA', 'sinceTimePeriod': '2026-06'}).items()))
prueba('EUROSTAT conf consumidor', lambda: list(aa.eurostat_serie('ei_bsco_m', {'geo': 'EA20', 'indic': 'BS-CSMCI', 's_adj': 'SA', 'unit': 'BAL', 'sinceTimePeriod': '2026-06'}).items()))
# FRED
for s in ['DGORDER', 'ADXTNO', 'GACDINA066MSFRBNY', 'GACDFSA066MSFRBPHI', 'UMCSENT']:
    prueba('FRED ' + s, lambda s=s: aa.fred_obs(s, 3))
# StatCan
prueba('STATCAN retail 52367097', lambda: aa.statcan([52367097], 4))
# INE
prueba('INE IPC251856', lambda: get('https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/IPC251856?nult=2')[:500])
prueba('INE tablas IPC', lambda: [(t['Id'], t['Nombre']) for t in json.loads(get('https://servicios.ine.es/wstempus/js/ES/TABLAS_OPERACION/IPC')) if re.search('adelantad|general|subyacente|ECOICOP', t['Nombre'], re.I)][:25])
prueba('INE operaciones', lambda: [(o['Id'], o['Codigo'], o['Nombre']) for o in json.loads(get('https://servicios.ine.es/wstempus/js/ES/OPERACIONES_DISPONIBLES')) if re.search('adelantad|Población Activa|Comercio al por menor|Precios de Consumo', o['Nombre'], re.I)])
# Bancos centrales
prueba('BOE IADB', lambda: get('https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&SeriesCodes=IUDBEDR,LPMVTVX,LPMVTVJ&UsingCodes=Y&CSVF=TN&Datefrom=01/Sep/2026&Dateto=now')[-600:])
prueba('BOE RSS', lambda: re.findall(r'<title>([^<]*)</title>', get('https://www.bankofengland.co.uk/rss/news'))[:12])
prueba('BOC RSS', lambda: re.findall(r'<title>([^<]*)</title>', get('https://www.bankofcanada.ca/content_type/press-releases/feed/'))[:10])
prueba('BOC Valet', lambda: get('https://www.bankofcanada.ca/valet/observations/V39079/json?recent=3')[-300:])
prueba('BCE RSS', lambda: re.findall(r'<title>([^<]*)</title>', get('https://www.ecb.europa.eu/rss/press.html'))[:12])
prueba('BCE datos DFR', lambda: get('https://data-api.ecb.europa.eu/service/data/FM/B.U2.EUR.4F.KR.DFR.LEV?lastNObservations=2&format=csvdata')[-400:])
