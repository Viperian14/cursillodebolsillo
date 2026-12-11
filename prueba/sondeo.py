import json, re, sys, urllib.request
sys.path.insert(0, 'scripts')
import actualizar_actuales as aa
UA = {'User-Agent': 'cdb-actuales (cursillodebolsillo.com)'}
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
        return r.read().decode('utf-8', 'ignore')
def prueba(nombre, fn):
    try:
        print('==', nombre, '→', str(fn())[:1500])
    except Exception as ex:
        print('==', nombre, 'ERROR', repr(ex)[:300])
def st(t, pat):
    return [(s['COD'], s['Nombre']) for s in json.loads(get('https://servicios.ine.es/wstempus/js/ES/SERIES_TABLA/%d' % t)) if re.search(pat, s['Nombre'], re.I)]
prueba('subyacente 76130', lambda: st(76130, r'^Nacional.*sin alimentos no elaborados ni productos energ.*Variaci'))
prueba('IPCA 76102', lambda: st(76102, r'^Nacional\. Índice general\. Variaci'))
prueba('IPCA 76107', lambda: st(76107, r'^Nacional\. Índice general\. Variaci'))
prueba('IPCA 76111', lambda: st(76111, r'^Nacional\. Índice general\. Variaci'))
prueba('IPCA 76116', lambda: st(76116, r'^Nacional\. Índice general\. Variaci'))
prueba('EPA 65334', lambda: st(65334, r'Ambos sexos.*Total Nacional.*Todas las edades|Total Nacional.*Ambos sexos.*Todas las edades')[:5])
prueba('EPA 65219', lambda: st(65219, r'Ambos sexos')[:6])
for t in (2237, 2241, 2251, 2255):
    prueba('ICM %d' % t, lambda t=t: st(t, r'General.*(precios constantes|Precios constantes).*(Corregid|Serie corregida).*Variaci')[:6])
def ine_ult(cod):
    j = json.loads(get('https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/%s?nult=2' % cod))
    return [(d['Anyo'], d['FK_Periodo'], d['Valor']) for d in j['Data']]
prueba('ult IPC290752', lambda: ine_ult('IPC290752'))
prueba('statcan coord', lambda: aa.http_json('https://www150.statcan.gc.ca/t1/wds/rest/getDataFromCubePidCoordAndLatestNPeriods', json.dumps([{'productId': 20100056, 'coordinate': '1.1.1.2.0.0.0.0.0.0', 'latestN': 3}]).encode())[0]['object']['vectorDataPoint'])
prueba('eurostat ESI', lambda: list(aa.eurostat_serie('ei_bssi_m_r2', {'geo': 'EA20', 'indic': 'BS-ESI-I', 's_adj': 'SA', 'sinceTimePeriod': '2026-09'}).items()))
prueba('eurostat cons', lambda: list(aa.eurostat_serie('ei_bssi_m_r2', {'geo': 'EA20', 'indic': 'BS-CSMCI-BAL', 's_adj': 'SA', 'sinceTimePeriod': '2026-09'}).items()))
