import json, re, sys, urllib.request, urllib.parse
sys.path.insert(0, 'scripts')
import actualizar_actuales as aa
UA = {'User-Agent': 'cdb-actuales (cursillodebolsillo.com)'}
def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read().decode('utf-8', 'ignore')
def prueba(nombre, fn):
    try:
        print('==', nombre, '→', str(fn())[:1500])
    except Exception as ex:
        print('==', nombre, 'ERROR', repr(ex)[:300])
def ine_series_tabla(t, pat):
    out = []
    for s in json.loads(get('https://servicios.ine.es/wstempus/js/ES/SERIES_TABLA/%d' % t)):
        if re.search(pat, s['Nombre'], re.I):
            out.append((s['COD'], s['Nombre']))
    return out
prueba('INE 76134 tasas general', lambda: ine_series_tabla(76134, r'^Nacional'))
prueba('INE subyacente', lambda: [(t['Id'], t['Nombre']) for t in json.loads(get('https://servicios.ine.es/wstempus/js/ES/TABLAS_OPERACION/IPC')) if re.search('subyacente|especiales', t['Nombre'], re.I)])
prueba('INE IPCA tablas', lambda: [(t['Id'], t['Nombre']) for t in json.loads(get('https://servicios.ine.es/wstempus/js/ES/TABLAS_OPERACION/IPCA'))][:8])
prueba('INE EPA tablas paro', lambda: [(t['Id'], t['Nombre']) for t in json.loads(get('https://servicios.ine.es/wstempus/js/ES/TABLAS_OPERACION/EPA')) if re.search(r'^Tasas de paro', t['Nombre'], re.I)][:8])
prueba('INE ICM tablas', lambda: [(t['Id'], t['Nombre']) for t in json.loads(get('https://servicios.ine.es/wstempus/js/ES/TABLAS_OPERACION/ICM'))][:12])
prueba('FRED search empire', lambda: [(s['id'], s['title'][:70], s['last_updated']) for s in aa.http_json('https://api.stlouisfed.org/fred/series/search?' + urllib.parse.urlencode({'search_text': 'empire state manufacturing general business conditions', 'api_key': aa.FRED_KEY, 'file_type': 'json', 'limit': 6}))['seriess']])
prueba('FRED last_updated Philly', lambda: [(s['id'], s['last_updated']) for s in aa.http_json('https://api.stlouisfed.org/fred/series?' + urllib.parse.urlencode({'series_id': 'GACDFSA066MSFRBPHI', 'api_key': aa.FRED_KEY, 'file_type': 'json'}))['seriess']])
prueba('FRED last_updated DGORDER', lambda: [(s['id'], s['last_updated']) for s in aa.http_json('https://api.stlouisfed.org/fred/series?' + urllib.parse.urlencode({'series_id': 'DGORDER', 'api_key': aa.FRED_KEY, 'file_type': 'json'}))['seriess']])
def statcan_meta():
    j = aa.http_json('https://www150.statcan.gc.ca/t1/wds/rest/getCubeMetadata', json.dumps([{'productId': 20100056}]).encode())
    o = j[0]['object']
    return [(d['dimensionNameEn'], [(m['memberId'], m['memberNameEn']) for m in d['member']][:6]) for d in o['dimension']]
prueba('STATCAN 20100056 meta', statcan_meta)
prueba('EUROSTAT ESI dims', lambda: (lambda j: {k: list(v['category']['index'])[:12] for k, v in j['dimension'].items() if k != 'time'})(aa.http_json('https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/ei_bssi_m_r2?format=JSON&lang=EN&geo=EA20&sinceTimePeriod=2026-10')))
prueba('BOE IADB fechas', lambda: get('https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&SeriesCodes=IUDBEDR&UsingCodes=Y&CSVF=TN&Datefrom=01/Dec/2026&Dateto=now')[-300:])
prueba('BOE hipotecas', lambda: get('https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&SeriesCodes=LPMVTVX,LPMVTVJ&UsingCodes=Y&CSVF=TN&Datefrom=01/Jun/2026&Dateto=now')[-400:])
prueba('BOC valet', lambda: json.loads(get('https://www.bankofcanada.ca/valet/observations/V39079/json?recent=3'))['observations'])
