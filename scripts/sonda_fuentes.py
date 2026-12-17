#!/usr/bin/env python3
"""Prueba de fuentes nuevas para el bot de datos reales (se lanza con el modo sonda).
Guarda en sonda_fuentes.json lo que devuelve cada API (recortado) o el error. No usa datos del calendario."""
import json, os, time, urllib.error, urllib.request, urllib.parse, datetime as dt

R = {'hecho': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
UA = {'User-Agent': 'Mozilla/5.0 (compatible; cdb-actuales/1.0)', 'Accept': 'application/json'}


def get(url, data=None, headers=None):
    h = dict(UA)
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode('utf-8'))


def probar(nombre, fn):
    try:
        R[nombre] = fn()
    except Exception as ex:
        msg = str(ex)
        for k in ('EIA_KEY', 'ALPHAVANTAGE_KEY'):
            if os.environ.get(k):
                msg = msg.replace(os.environ[k], '***')
        R[nombre] = 'ERROR: ' + msg[:300]


def eurostat(ds, params):
    q = urllib.parse.urlencode(dict(params, format='JSON', lang='EN'))
    j = get('https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/%s?%s' % (ds, q))
    idx = j['dimension']['time']['category']['index']
    v = j.get('value', {})
    return {t: v.get(str(i)) for t, i in sorted(idx.items(), key=lambda x: x[1])}


probar('eurostat_pib', lambda: {g: eurostat('namq_10_gdp', {'geo': g, 'unit': 'CLV_PCH_PRE', 's_adj': 'SCA', 'na_item': 'B1GQ', 'sinceTimePeriod': '2026-Q1'}) for g in ('EA20', 'DE', 'FR', 'ES')})
probar('eurostat_pib_aa', lambda: eurostat('namq_10_gdp', {'geo': 'EA20', 'unit': 'CLV_PCH_SM', 's_adj': 'SCA', 'na_item': 'B1GQ', 'sinceTimePeriod': '2026-Q1'}))
probar('eurostat_paro', lambda: {g: eurostat('une_rt_m', {'geo': g, 's_adj': 'SA', 'age': 'TOTAL', 'sex': 'T', 'unit': 'PC_ACT', 'sinceTimePeriod': '2026-06'}) for g in ('EA20', 'EA', 'EA21', 'EU27_2020')})
probar('eurostat_hicp_flash', lambda: eurostat('prc_hicp_manr', {'geo': 'EA', 'coicop': 'CP00', 'sinceTimePeriod': '2026-08'}))
probar('eurostat_hicp_paises', lambda: {g: eurostat('prc_hicp_manr', {'geo': g, 'coicop': 'CP00', 'sinceTimePeriod': '2026-08'}) for g in ('DE', 'FR', 'ES')})


ONS_RUTA = {
    'd7g7': 'economy/inflationandpriceindices/timeseries/d7g7/mm23',
    'dko8': 'economy/inflationandpriceindices/timeseries/dko8/mm23',
    'mgsx': 'employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms',
    'ihyq': 'economy/grossdomesticproductgdp/timeseries/ihyq/qna',
    'ecy2': 'economy/grossdomesticproductgdp/timeseries/ecy2/mgdp',
    'j5ek': 'businessindustryandtrade/retailindustry/timeseries/j5ek/drsi',
}


def ons(serie):
    j = get('https://www.ons.gov.uk/%s/data' % ONS_RUTA[serie])
    out = {'titulo': j.get('description', {}).get('title'), 'publicado': j.get('description', {}).get('releaseDate')}
    for per in ('months', 'quarters'):
        if j.get(per):
            out[per] = [(p['date'], p['value']) for p in j[per][-3:]]
    return out


for s in ONS_RUTA:
    probar('ons_' + s, lambda s=s: ons(s))


def statcan(vecs):
    body = json.dumps([{'vectorId': v, 'latestN': 3} for v in vecs]).encode()
    j = get('https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorsAndLatestNPeriods', body, {'Content-Type': 'application/json'})
    out = {}
    for it in j:
        o = it.get('object') or {}
        out[str(o.get('vectorId'))] = [(p.get('refPer'), p.get('value'), p.get('releaseTime')) for p in o.get('vectorDataPoint', [])]
    return out


probar('statcan', lambda: statcan([41690973, 41690914, 2062811, 2062815, 65201210]))


def abs_(flow, key):
    j = get('https://data.api.abs.gov.au/rest/data/%s/%s?lastNObservations=3&dimensionAtObservation=AllDimensions&format=jsondata' % (flow, key),
            headers={'Accept': 'application/vnd.sdmx.data+json'})
    data = j.get('data', j)
    st = data.get('structure') or (data.get('structures') or [{}])[0] or j.get('structure')
    if not st:
        return {'claves': list(j.keys()), 'claves_data': list(data.keys()) if isinstance(data, dict) else None}
    ds = data['dataSets'][0]
    obs = ds.get('observations', {})
    tdim = [d for d in st['dimensions']['observation'] if d['id'] == 'TIME_PERIOD'][0]
    return {'n': len(obs), 'tiempos': [v['id'] for v in tdim['values']][-4:], 'muestra': list(obs.items())[-4:]}


probar('abs_paro', lambda: abs_('ABS,LF,1.0.0', 'M13.3.1599.20.AUS.M'))
probar('abs_empleo', lambda: abs_('ABS,LF,1.0.0', 'M3.3.1599.20.AUS.M'))
probar('abs_flujos_cpi', lambda: [f['id'] for f in get('https://data.api.abs.gov.au/rest/dataflow/ABS', headers={'Accept': 'application/vnd.sdmx.structure+json'})['data']['dataflows'] if 'CPI' in f['id']])


def av(sym):
    k = os.environ.get('ALPHAVANTAGE_KEY', '')
    if not k:
        return 'Sin ALPHAVANTAGE_KEY'
    j = get('https://www.alphavantage.co/query?function=EARNINGS&symbol=%s&apikey=%s' % (sym, k))
    if 'quarterlyEarnings' not in j:
        return {kk: str(vv)[:200] for kk, vv in j.items()}
    return j['quarterlyEarnings'][:2]


probar('alphavantage_HD', lambda: av('HD'))
import time
time.sleep(2)
probar('alphavantage_NVDA', lambda: av('NVDA'))


def eia(serie):
    k = os.environ.get('EIA_KEY', '')
    if not k:
        return 'Sin EIA_KEY'
    q = urllib.parse.urlencode({'api_key': k, 'start': (dt.date.today() - dt.timedelta(days=30)).isoformat()})
    j = get('https://api.eia.gov/v2/seriesid/%s?%s' % (serie, q))
    d = (j.get('response') or {}).get('data', [])
    return sorted([(r.get('period'), r.get('value')) for r in d], reverse=True)[:3] or {kk: str(vv)[:200] for kk, vv in j.items()}


probar('eia_crudo', lambda: eia('PET.WCESTUS1.W'))
probar('eia_gas', lambda: eia('NG.NW2_EPG0_SWO_R48_BCF.W'))

# Agenda de la semana (exportación pública de ForexFactory): previsión y anterior de cada dato.
def ff(semana):
    req = urllib.request.Request('https://nfs.faireconomy.media/ff_calendar_%s.json' % semana, headers={'User-Agent': UA['User-Agent']})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode('utf-8'))


probar('ff_esta_semana', lambda: ff('thisweek'))
probar('ff_semana_que_viene', lambda: ff('nextweek'))


# Calendario con valores reales (investing.com y ForexFactory en HTML), para rellenar a mano.
def investing(desde, hasta):
    paises = ['5', '72', '17', '22', '26', '4', '6', '25', '35', '37']
    datos = urllib.parse.urlencode([('country[]', c) for c in paises] + [('importance[]', i) for i in ('1', '2', '3')] +
                                   [('dateFrom', desde), ('dateTo', hasta), ('timeZone', '58'), ('timeFilter', 'timeOnly'), ('currentTab', 'custom'), ('limit_from', '0')]).encode()
    req = urllib.request.Request('https://www.investing.com/economic-calendar/Service/getCalendarFilteredData', data=datos, headers={
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36',
        'X-Requested-With': 'XMLHttpRequest', 'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json, text/javascript, */*; q=0.01',
        'Referer': 'https://www.investing.com/economic-calendar/'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode('utf-8'))


def guardar_html(nombre, fn):
    try:
        v = fn()
        html = v.get('data') if isinstance(v, dict) else v
        open(nombre, 'w', encoding='utf-8').write(html or '')
        R[nombre] = 'OK %d caracteres' % len(html or '')
    except Exception as ex:
        R[nombre] = 'ERROR: ' + str(ex)[:300]


def ffhtml(semana):
    req = urllib.request.Request('https://www.forexfactory.com/calendar?week=' + semana, headers={
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36', 'Accept': 'text/html'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode('utf-8', 'replace')


def investing_tramos(desde, hasta, dias=2):
    d0, d1, partes = dt.date.fromisoformat(desde), dt.date.fromisoformat(hasta), []
    while d0 <= d1:
        fin = min(d0 + dt.timedelta(days=dias - 1), d1)
        for intento in range(4):
            try:
                partes.append((investing(d0.isoformat(), fin.isoformat()) or {}).get('data') or '')
                break
            except urllib.error.HTTPError as ex:
                if ex.code != 429 or intento == 3:
                    raise
                time.sleep(30 * (intento + 1))
        time.sleep(6)
        d0 = fin + dt.timedelta(days=1)
    return '\n'.join(partes)


hoy = dt.date.today()
guardar_html('sonda_investing.html', lambda: investing_tramos((hoy - dt.timedelta(days=21)).isoformat(), (hoy + dt.timedelta(days=13)).isoformat()))
guardar_html('sonda_ff.html', lambda: ffhtml('nov23.2026'))


def texto_eia(url, n=2500):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36',
                                               'Accept': 'text/html,text/csv,application/json,*/*'})
    with urllib.request.urlopen(req, timeout=40) as r:
        b = r.read().decode('utf-8', 'replace')
    i = b.find('Crude Oil') if 'Crude Oil' in b else 0
    return {'len': len(b), 'inicio': b[:n], 'crudo': b[max(0, i - 300):i + 1500]}


for nombre, url in (('wpsr_table1', 'https://ir.eia.gov/wpsr/table1.csv'), ('wpsr_table4', 'https://ir.eia.gov/wpsr/table4.csv'),
                    ('ngs_json', 'https://ir.eia.gov/ngs/wngsr.json'), ('ngs_csv', 'https://ir.eia.gov/ngs/ngs.csv'),
                    ('ngs_txt', 'https://ir.eia.gov/ngs/wngsr.txt'),
                    ('wpsr_table1_web', 'https://www.eia.gov/petroleum/supply/weekly/csv/table1.csv'),
                    ('wpsr_html', 'https://www.eia.gov/petroleum/supply/weekly/'),
                    ('wpsr_dnav', 'https://www.eia.gov/dnav/pet/pet_stoc_wstk_dcu_nus_w.htm'),
                    ('wpsr_highlights', 'https://ir.eia.gov/wpsr/wpsrsummary.pdf')):
    probar(nombre, lambda url=url: texto_eia(url))


def eia_ahora():
    import sys as _s
    _s.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
    import actualizar_actuales as aa
    hoy = dt.date.today()
    out = {}
    for n in range(0, 8):
        dd = hoy - dt.timedelta(days=n)
        for nombre, fn in (('crudo', aa.crudo_wpsr), ('gas', aa.gas_wngsr)):
            try:
                v = fn(dd)
            except Exception as ex:
                v = 'ERROR ' + str(ex)[:150]
            if v is not None:
                out['%s %s' % (nombre, dd)] = v
    return out


probar('eia_al_momento', eia_ahora)


def wpsr_frases():
    import re as _re, sys as _s
    _s.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
    import actualizar_actuales as aa
    h = _re.sub(r'\s+', ' ', _re.sub(r'<[^>]+>', ' ', aa.texto_web('https://www.eia.gov/petroleum/supply/weekly/')))
    out = [h[max(0, m.start() - 250):m.start() + 350] for m in _re.finditer(r'(?i)crude oil inventor', h)][:4]
    out += [h[max(0, m.start() - 80):m.start() + 120] for m in _re.finditer(r'(?i)week ending', h)][:3]
    links = _re.findall(r'href="([^"]*(?:csv|xls|pdf|txt)[^"]*)"', aa.texto_web('https://www.eia.gov/petroleum/supply/weekly/'))[:40]
    return {'frases': out, 'enlaces': links}


probar('wpsr_frases', wpsr_frases)


def wpsr_rutas():
    import sys as _s
    _s.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
    import actualizar_actuales as aa
    out = {}
    for u in ('https://ir.eia.gov/wpsr/summary.txt', 'https://ir.eia.gov/wpsr/wpsr.csv', 'https://ir.eia.gov/wpsr/psw00.csv',
              'https://ir.eia.gov/wpsr/psw01.2.csv', 'https://ir.eia.gov/wpsr/wpsr.json', 'https://ir.eia.gov/wpsr/table4.csv'):
        try:
            t = aa.texto_web(u)
            out[u] = t[:1500]
        except Exception as ex:
            out[u] = 'ERROR ' + str(ex)[:100]
    return out


probar('wpsr_rutas', wpsr_rutas)


json.dump(R, open('sonda_fuentes.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(json.dumps(R, ensure_ascii=False)[:3000])
