#!/usr/bin/env python3
"""Rellena actuales.json con los datos reales de EE. UU. ya publicados (BLS y FRED).

Lee el calendario de index.html, busca los eventos de hoy o anteriores que aún no tienen
valor real ("act") y, si BLS/FRED ya tienen el dato del mes o la semana que toca, lo escribe
en el formato de la página. Solo usa la biblioteca estándar de Python.
Claves en variables de entorno: BLS_KEY y FRED_KEY.
"""
import json, os, re, sys, time, subprocess, datetime as dt
from zoneinfo import ZoneInfo
import urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def leer_web():
    """index.html sin cifrar (la web va cifrada en el repositorio; la llave está en el secreto CDB_LLAVE)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import web_clave
    return web_clave.leer(os.path.join(ROOT, 'index.html'))

BLS_KEY = os.environ.get('BLS_KEY', '')
FRED_KEY = os.environ.get('FRED_KEY', '')
MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']


# ---------- utilidades de formato ----------
def pct(x, sign=True):
    s = ('%.1f' % abs(x)).replace('.', ',')
    if not sign:
        return s + '%'
    return ('+' if x >= 0 else '−') + s + '%'


def num_mil(x):
    s = '%d' % round(abs(x))
    return ('+' if x >= 0 else '−') + s + ' mil'


def parse_num(s):
    """Primer número de un texto en español ('+0,5% m/m', '−3,2 M', '195 mil')."""
    if not s:
        return None
    m = re.search(r'[+\-−]?\s?\d+(?:[.,]\d+)?', s.replace('−', '-'))
    if not m:
        return None
    t = m.group(0).replace(' ', '')
    if ',' in t:
        t = t.replace('.', '').replace(',', '.')
    try:
        return float(t)
    except ValueError:
        return None


def res_from(act, fc, higher_is_better, tol=0.0):
    if higher_is_better is None:   # sin dirección clara (p. ej. decisiones de tipos): no se valora
        return ''
    a, f = parse_num(act), parse_num(fc)
    if a is None or f is None or abs(a - f) <= tol:
        return ''
    better = a > f if higher_is_better else a < f
    return 'up' if better else 'down'


# ---------- descargas ----------
def http_json(url, data=None):
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json', 'User-Agent': 'cdb-actuales'})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode('utf-8'))


def bls_series(ids, year):
    """{serie: {(año, mes): valor}} con el año anterior y el actual."""
    body = {'seriesid': ids, 'startyear': str(year - 1), 'endyear': str(year)}
    if BLS_KEY:
        body['registrationkey'] = BLS_KEY
    j = http_json('https://api.bls.gov/publicAPI/v2/timeseries/data/', json.dumps(body).encode())
    if j.get('status') != 'REQUEST_SUCCEEDED':
        raise RuntimeError('BLS: ' + '; '.join(j.get('message') or [str(j.get('status'))]))
    out = {}
    for s in j['Results']['series']:
        d = {}
        for p in s['data']:
            if p['period'].startswith('M') and p['period'] != 'M13' and p['value'] not in ('-', ''):
                d[(int(p['year']), int(p['period'][1:]))] = float(p['value'])
        out[s['seriesID']] = d
    return out


def fred_obs(series, limit=26):
    q = urllib.parse.urlencode({'series_id': series, 'api_key': FRED_KEY, 'file_type': 'json', 'sort_order': 'desc', 'limit': limit})
    j = http_json('https://api.stlouisfed.org/fred/series/observations?' + q)
    return [(o['date'], float(o['value'])) for o in j['observations'] if o['value'] not in ('.', '')]


def latest_month(d):
    return max(d) if d else None


def prev_month(ym, back=1):
    y, m = ym
    m -= back
    while m <= 0:
        m += 12
        y -= 1
    return (y, m)


def mm(d, ym):
    a, b = d.get(ym), d.get(prev_month(ym))
    return None if a is None or b is None else (a / b - 1) * 100


def yy(d, ym):
    a, b = d.get(ym), d.get(prev_month(ym, 12))
    return None if a is None or b is None else (a / b - 1) * 100


# ---------- calculadores por tipo de evento (devuelven (act, titular_numerico, mejor_si_sube)) ----------
def calc_cpi(month, year):
    ids = ['CUSR0000SA0', 'CUSR0000SA0L1E', 'CUUR0000SA0', 'CUUR0000SA0L1E']
    s = bls_series(ids, year)
    ym = latest_month(s['CUSR0000SA0'])
    if not ym or ym[1] != month:
        return None
    g_m, c_m = mm(s['CUSR0000SA0'], ym), mm(s['CUSR0000SA0L1E'], ym)
    g_y, c_y = yy(s['CUUR0000SA0'], ym), yy(s['CUUR0000SA0L1E'], ym)
    act = 'General %s m/m · %s a/a\nSubyacente %s m/m · %s a/a' % (pct(g_m), pct(g_y, False), pct(c_m), pct(c_y, False))
    return act, False


def calc_ppi(month, year):
    ids = ['WPSFD4', 'WPSFD49104', 'WPUFD4', 'WPUFD49104']
    s = bls_series(ids, year)
    ym = latest_month(s['WPSFD4'])
    if not ym or ym[1] != month:
        return None
    act = 'General %s m/m · %s a/a\nSubyacente %s m/m · %s a/a' % (
        pct(mm(s['WPSFD4'], ym)), pct(yy(s['WPUFD4'], ym), False), pct(mm(s['WPSFD49104'], ym)), pct(yy(s['WPUFD49104'], ym), False))
    return act, False


def calc_import(month, year):
    s = bls_series(['EIUIR', 'EIUIQ'], year)
    ym = latest_month(s['EIUIR'])
    if not ym or ym[1] != month or latest_month(s['EIUIQ']) != ym:
        return None
    act = 'Importaciones %s m/m · %s a/a\nExportaciones %s m/m · %s a/a' % (
        pct(mm(s['EIUIR'], ym)), pct(yy(s['EIUIR'], ym), False), pct(mm(s['EIUIQ'], ym)), pct(yy(s['EIUIQ'], ym), False))
    return act, False


def eurostat_hicp(coicop, year=None):
    year = year or dt.datetime.now(dt.timezone.utc).year
    url = ('https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr'
           '?format=JSON&lang=EN&geo=EA&unit=RCH_A&coicop18=%s&sinceTimePeriod=%d-01' % (coicop, year))
    j = http_json(url)
    idx = j['dimension']['time']['category']['index']
    vals = j.get('value', {})
    return {t: vals.get(str(i)) for t, i in idx.items()}


def calc_hicp(month, year):
    key = '%d-%02d' % (year, month)
    g, c = eurostat_hicp('TOTAL', year), eurostat_hicp('TOT_X_NRG_FOOD', year)
    if g.get(key) is None or c.get(key) is None:
        return None
    return 'General %s a/a\nSubyacente %s a/a' % (pct(g[key], False), pct(c[key], False)), False


def calc_nfp(month, year):
    s = bls_series(['CES0000000001', 'LNS14000000'], year)
    emp, un = s['CES0000000001'], s['LNS14000000']
    ym = latest_month(emp)
    if not ym or ym[1] != month:
        return None
    diff = emp[ym] - emp[prev_month(ym)]
    return '%s · paro %s' % (num_mil(diff), ('%.1f' % un[ym]).replace('.', ',') + '%'), True


def fred_month_event(series):
    def f(month, year):
        o = fred_obs(series, 16)
        if not o:
            return None
        d, v = o[0]
        y, m = int(d[:4]), int(d[5:7])
        if m != month:
            return None
        prev = o[1][1]
        yago = next((val for dd, val in o if dd[:4] == str(y - 1) and int(dd[5:7]) == m), None)
        act = pct((v / prev - 1) * 100) + ' m/m'
        if yago:
            act += ' · ' + pct((v / yago - 1) * 100, False) + ' a/a'
        return act, True
    return f


def calc_claims(month, year, ev_date):
    o = fred_obs('ICSA', 6)
    if not o:
        return None
    d, v = o[0]
    obs = dt.date.fromisoformat(d)
    if not (ev_date - dt.timedelta(days=8) <= obs <= ev_date):
        return None
    return '%d mil' % round(v / 1000), False


NOTAS = {'2 años': ('Note', ('2-Year',)), '3 años': ('Note', ('3-Year',)), '5 años': ('Note', ('5-Year',)), '7 años': ('Note', ('7-Year',)), '10 años': ('Note', ('10-Year', '9-Year')), '20 años': ('Bond', ('20-Year', '19-Year')), '30 años': ('Bond', ('30-Year', '29-Year'))}
TERMINOS = {'4 semanas': '4-Week', '6 semanas': '6-Week', '52 semanas': '52-Week', '3 meses': '13-Week', '6 meses': '26-Week'}


def calc_subasta(ev, d):
    """Rendimiento adjudicado de las subastas del Tesoro de EE. UU. (fiscaldata.treasury.gov, sin clave).
    Letras: tipo de descuento. Notas y bonos: rendimiento (high_yield)."""
    letra = next((v for k, v in TERMINOS.items() if k in ev), None) if 'letras' in ev else None
    nota = None
    if not letra:
        for k, (tipo, pref) in NOTAS.items():
            if k in ev:
                nota = (tipo, pref)
    if not letra and not nota:
        return None
    tipo = 'Bill' if letra else nota[0]
    campo = 'high_discnt_rate' if letra else 'high_yield'
    q = urllib.parse.urlencode({'filter': 'security_type:eq:%s,auction_date:eq:%s' % (tipo, d.isoformat()), 'fields': 'security_term,%s' % campo, 'page[size]': '20'}, safe=':,[]')
    j = http_json('https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/auctions_query?' + q)
    for row in j.get('data') or []:
        term = row.get('security_term') or ''
        ok = term == letra if letra else any(term.startswith(x) for x in nota[1])
        v = row.get(campo)
        if ok and v not in (None, '', 'null'):
            return ('%s%%' % v.rstrip('0').rstrip('.')).replace('.', ','), False
    # Respaldo: TreasuryDirect publica los resultados al momento (fiscaldata puede tardar horas o un día)
    try:
        q2 = urllib.parse.urlencode({'format': 'json', 'type': tipo, 'dateFieldName': 'auctionDate', 'startDate': d.isoformat(), 'endDate': d.isoformat()})
        j2 = http_json('https://www.treasurydirect.gov/TA_WS/securities/auctioned?' + q2)
        campo2 = 'highRate' if letra else 'highYield'
        for row in (j2 if isinstance(j2, list) else []):
            if (row.get('competitiveAuctionCloseDate') or '')[:10] != d.isoformat():
                continue
            term = row.get('securityTerm') or ''
            ok = term == letra if letra else any(term.startswith(x) for x in nota[1])
            v = str(row.get(campo2) or '').strip()
            if ok and v not in ('', 'null', 'None'):
                return ('%s%%' % v.rstrip('0').rstrip('.')).replace('.', ','), False
    except Exception as ex:
        print('Respaldo TreasuryDirect sin datos: %s' % ex, file=sys.stderr)
    return None


def calc_fed(d):
    """Rango objetivo de los fondos federales tras la reunión (FRED: DFEDTARL/DFEDTARU)."""
    lo, hi = fred_obs('DFEDTARL', 1), fred_obs('DFEDTARU', 1)
    if not lo or not hi or dt.date.fromisoformat(lo[0][0]) < d:
        return None
    # Sin valoración automática: la previsión suele ser un texto ("pausa descontada…") y no una cifra comparable.
    return 'Tipos %s–%s%%' % (('%.2f' % lo[0][1]).replace('.', ','), ('%.2f' % hi[0][1]).replace('.', ',')), None


# ---------- más series de EE. UU. (FRED, misma clave) ----------
def es_num(x, dec=1):
    return ('%.*f' % (dec, x)).replace('.', ',')


def millones(miles):
    """1221 (miles) -> '1,221 M'."""
    return es_num(miles / 1000.0, 3) + ' M'


def mil_m_dolares(millones_usd):
    """-59600 (millones de $) -> '−59,6 mil M$'."""
    v = millones_usd / 1000.0
    s = es_num(abs(v))
    if s.endswith(',0'):
        s = s[:-2]
    return ('−' if v < 0 else '') + s + ' mil M$'


def obs_mes(series, month, year, n=16):
    """Devuelve (valor, anterior, hace_un_año) de la observación mensual del mes pedido, o None."""
    o = fred_obs(series, n)
    for i, (d, v) in enumerate(o):
        if int(d[:4]) == year and int(d[5:7]) == month:
            prev = o[i + 1][1] if i + 1 < len(o) else None
            yago = next((val for dd, val in o if int(dd[:4]) == year - 1 and int(dd[5:7]) == month), None)
            return v, prev, yago
    return None


def anio_de_mes(month, ev_date):
    """El dato de diciembre publicado en enero es del año anterior."""
    return ev_date.year - 1 if month > ev_date.month else ev_date.year


def calc_nivel_millones(series):
    """Inicios de viviendas o permisos: nivel en millones (anualizado)."""
    def f(month, year, d):
        r = obs_mes(series, month, anio_de_mes(month, d))
        return (millones(r[0]), True) if r else None
    return f


def calc_var_mensual(series):
    def f(month, year, d):
        r = obs_mes(series, month, anio_de_mes(month, d))
        if not r or not r[1]:
            return None
        return pct((r[0] / r[1] - 1) * 100), True
    return f


def calc_jolts(month, year, d):
    r = obs_mes('JTSJOL', month, anio_de_mes(month, d))
    return (millones(r[0]), True) if r else None


def calc_balanza(month, year, d):
    r = obs_mes('BOPGSTB', month, anio_de_mes(month, d))
    return (mil_m_dolares(r[0]), True) if r else None


def calc_presupuesto(month, year, d):
    r = obs_mes('MTSDS133FMS', month, anio_de_mes(month, d))
    return (mil_m_dolares(r[0]), True) if r else None


def trimestre_in(ev):
    m = re.search(r'(\d)\s*\.?\s*(?:er|º|o|ᵉʳ)?\s*trimestre', ev) or re.search(r'\b([1-4])T\b', ev)
    if m:
        return int(m.group(1))
    for i, w in enumerate(('primer', 'segundo', 'tercer', 'cuarto')):
        if re.search(r'\b%s\s+trimestre' % w, ev):
            return i + 1
    return None


def obs_trimestre(series, q, year, n=8):
    """Valor y anterior de una serie trimestral de FRED (la fecha es el primer día del trimestre)."""
    o = fred_obs(series, n)
    mes = 3 * (q - 1) + 1
    for i, (dd, v) in enumerate(o):
        if int(dd[:4]) == year and int(dd[5:7]) == mes:
            return v, (o[i + 1][1] if i + 1 < len(o) else None)
    return None


def calc_pib(ev, d):
    """PIB real (tasa trimestral anualizada) y, si el evento lo nombra, el PCE del mes."""
    q = trimestre_in(ev)
    if not q:
        return None
    year = d.year - 1 if q == 4 and d.month <= 3 else d.year
    # Solo vale la cifra publicada ese día: si FRED aún muestra la estimación anterior (avance o 2.ª), se espera.
    qd = '%d-%02d-01' % (year, 3 * (q - 1) + 1)
    j = http_json('https://api.stlouisfed.org/fred/series/observations?' + urllib.parse.urlencode({
        'series_id': 'A191RL1Q225SBEA', 'api_key': FRED_KEY, 'file_type': 'json',
        'realtime_start': d.isoformat(), 'realtime_end': d.isoformat(), 'observation_start': qd, 'observation_end': qd}))
    o = [x for x in j.get('observations', []) if x.get('value') not in ('.', '', None)]
    if not o or o[0].get('realtime_start') != d.isoformat():
        return None
    g = (float(o[0]['value']),)
    act = 'PIB %s anualizado' % pct(g[0])
    mes = month_in(ev)
    if mes and 'PCE' in ev:
        try:
            yy_ = anio_de_mes(mes, d)
            p, c = obs_mes('PCEPI', mes, yy_), obs_mes('PCEPILFE', mes, yy_)
            if p and c and p[1] and c[1] and p[2] and c[2]:
                act += '\nPCE %s: %s m/m · %s a/a' % (MESES[mes - 1], pct((p[0] / p[1] - 1) * 100), pct((p[0] / p[2] - 1) * 100, False))
                act += '\nPCE subyacente: %s m/m · %s a/a' % (pct((c[0] / c[1] - 1) * 100), pct((c[0] / c[2] - 1) * 100, False))
        except Exception as ex:
            print('PCE sin datos: %s' % ex, file=sys.stderr)
    return act, True


def calc_eci(ev, d):
    q = trimestre_in(ev)
    if not q:
        return None
    r = obs_trimestre('ECIALLCIV', q, d.year)
    if not r or not r[1]:
        return None
    return pct((r[0] / r[1] - 1) * 100) + ' t/t', False



# ---------- Europa (Eurostat, sin clave) — añadido el 19-11-2026 ----------
def eurostat_serie(ds, params):
    q = urllib.parse.urlencode(dict(params, format='JSON', lang='EN'))
    j = http_json('https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/%s?%s' % (ds, q))
    idx = j['dimension']['time']['category']['index']
    v = j.get('value', {})
    return {tt: v.get(str(i)) for tt, i in idx.items()}


def trimestre_publicado(ev, d):
    """Trimestre del que va el dato: el del nombre o, si no lo trae, el anterior al de la fecha del evento."""
    q = trimestre_in(ev)
    year = d.year
    if not q:
        q = (d.month - 1) // 3
        if q == 0:
            q, year = 4, d.year - 1
    elif q == 4 and d.month <= 3:
        year = d.year - 1
    return q, year


def calc_pib_eurostat(geo):
    def f(ev, d):
        q, year = trimestre_publicado(ev, d)
        per = '%d-Q%d' % (year, q)
        tt = eurostat_serie('namq_10_gdp', {'geo': geo, 'unit': 'CLV_PCH_PRE', 's_adj': 'SCA', 'na_item': 'B1GQ', 'sinceTimePeriod': '%d-Q1' % (year - 1)})
        if tt.get(per) is None:
            return None
        act = pct(tt[per], False).replace('+', '') + ' t/t'
        aa = eurostat_serie('namq_10_gdp', {'geo': geo, 'unit': 'CLV_PCH_SM', 's_adj': 'SCA', 'na_item': 'B1GQ', 'sinceTimePeriod': '%d-Q1' % (year - 1)})
        if aa.get(per) is not None:
            act += ' · ' + pct(aa[per], False).replace('+', '') + ' a/a'
        return act, True
    return f


def mes_esperado(ev, d, retraso_dias_corte=5):
    """Mes del dato: el del nombre o, si no lo trae, el anterior (o dos antes si sale en los primeros días del mes)."""
    m = month_in(ev)
    if m:
        return m, anio_de_mes(m, d)
    atras = 2 if d.day <= retraso_dias_corte else 1
    y, mm_ = d.year, d.month - atras
    while mm_ <= 0:
        mm_ += 12
        y -= 1
    return mm_, y


def calc_paro_eurostat(geos):
    def f(ev, d):
        m, y = mes_esperado(ev, d)
        for geo in geos:
            tt = eurostat_serie('une_rt_m', {'geo': geo, 's_adj': 'SA', 'age': 'TOTAL', 'sex': 'T', 'unit': 'PC_ACT', 'sinceTimePeriod': '%d-01' % (y - 1)})
            v = tt.get('%d-%02d' % (y, m))
            if v is not None:
                return es_num(v) + '%', False
        return None
    return f


def calc_hicp_avance(ev, d):
    m = month_in(ev) or d.month
    return calc_hicp(m, anio_de_mes(m, d))


# ---------- Canadá (Statistics Canada, sin clave) ----------
def statcan(vecs, n=14):
    body = json.dumps([{'vectorId': v, 'latestN': n} for v in vecs]).encode()
    j = http_json('https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorsAndLatestNPeriods', body)
    out = {}
    for it in j:
        o = it.get('object') or {}
        out[o.get('vectorId')] = {p['refPer'][:7]: float(p['value']) for p in o.get('vectorDataPoint', []) if p.get('value') is not None}
    return out


def _mes_ant(ym):
    y, m = int(ym[:4]), int(ym[5:7]) - 1
    if m == 0:
        y, m = y - 1, 12
    return '%d-%02d' % (y, m)


def calc_empleo_canada(ev, d):
    m, y = mes_esperado(ev, d, retraso_dias_corte=12)
    s = statcan([2062811, 2062815])
    k = '%d-%02d' % (y, m)
    e, u = s.get(2062811, {}), s.get(2062815, {})
    if k not in e or k not in u or _mes_ant(k) not in e:
        return None
    ch = e[k] - e[_mes_ant(k)]
    return 'Empleo %s%s mil\nParo %s%%' % ('+' if ch >= 0 else '−', es_num(abs(ch)), es_num(u[k])), True


def calc_ipc_canada(ev, d):
    m, y = mes_esperado(ev, d, retraso_dias_corte=0)
    s = statcan([41690973], 14).get(41690973, {})
    k = '%d-%02d' % (y, m)
    ya = '%d-%02d' % (y - 1, m)
    if k not in s or _mes_ant(k) not in s or ya not in s:
        return None
    return 'General %s m/m · %s a/a' % (pct((s[k] / s[_mes_ant(k)] - 1) * 100), pct((s[k] / s[ya] - 1) * 100, False).replace('+', '')), False


def calc_pib_mensual_canada(ev, d):
    m = month_in(ev)
    s = statcan([65201210], 6).get(65201210, {})
    if not s:
        return None
    k = max(s) if not m else '%d-%02d' % (anio_de_mes(m, d), m)
    # el dato que sale en este evento es de hace dos meses
    if not m:
        y, mm_ = d.year, d.month - 2
        if mm_ <= 0:
            y, mm_ = y - 1, mm_ + 12
        k = '%d-%02d' % (y, mm_)
    if k not in s or _mes_ant(k) not in s:
        return None
    return '%s %s m/m' % (MESES[int(k[5:7]) - 1].capitalize(), pct((s[k] / s[_mes_ant(k)] - 1) * 100)), True



# ---------- Reino Unido (ONS, sin clave) ----------
ONS_RUTA = {
    'd7g7': 'economy/inflationandpriceindices/timeseries/d7g7/mm23',      # IPC general a/a
    'dko8': 'economy/inflationandpriceindices/timeseries/dko8/mm23',      # IPC subyacente a/a
    'mgsx': 'employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms',   # paro 3 meses
    'ihyq': 'economy/grossdomesticproductgdp/timeseries/ihyq/qna',        # PIB t/t
    'ecy2': 'economy/grossdomesticproductgdp/timeseries/ecy2/mgdp',       # PIB mensual m/m
    'j5ek': 'businessindustryandtrade/retailindustry/timeseries/j5ek/drsi',  # ventas minoristas m/m
}


def ons(serie, con_fecha=False):
    j = http_json('https://www.ons.gov.uk/%s/data' % ONS_RUTA[serie])
    out = {}
    for p in (j.get('months') or []) + (j.get('quarters') or []):
        try:
            out[p['date'].upper()] = float(p['value'])
        except (KeyError, ValueError, TypeError):
            pass
    if con_fecha:
        return out, (j.get('description') or {}).get('releaseDate', '')[:10]
    return out


MESES_EN = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']


def ons_mes(y, m):
    return '%d %s' % (y, MESES_EN[m - 1])


def ons_ant(k):
    y, m = int(k[:4]), MESES_EN.index(k[5:]) + 1
    return ons_mes(y - 1, 12) if m == 1 else ons_mes(y, m - 1)


def ons_mm(s, k):
    """Variación mensual en % a partir de un índice (PIB mensual y ventas minoristas vienen como índice)."""
    if k not in s or ons_ant(k) not in s:
        return None
    return (s[k] / s[ons_ant(k)] - 1) * 100


def calc_ipc_uk(ev, d):
    m, y = mes_esperado(ev, d, retraso_dias_corte=0)
    k = ons_mes(y, m)
    g, c = ons('d7g7'), ons('dko8')
    if k not in g or k not in c:
        return None
    return 'General %s a/a\nSubyacente %s a/a' % (pct(g[k], False), pct(c[k], False)), False


def calc_paro_uk(ev, d):
    """El último trimestre móvil publicado, solo si la ONS lo ha publicado el día del evento (o después)."""
    s, pub = ons('mgsx', con_fecha=True)
    if not pub or pub < (d - dt.timedelta(days=1)).isoformat():
        return None
    meses = sorted((k for k in s if len(k) == 8), key=lambda k: (int(k[:4]), MESES_EN.index(k[5:])))
    if not meses:
        return None
    k = meses[-1]
    # La ONS fecha cada trimestre móvil por su mes central (AUG = julio-septiembre).
    return 'Paro %s%% (3 meses a %s)' % (es_num(s[k]), MESES[(MESES_EN.index(k[5:]) + 1) % 12]), False


def calc_pib_uk(ev, d):
    m = month_in(ev)
    q = trimestre_in(ev)
    partes = []
    if q:
        q, year = trimestre_publicado(ev, d)
        s = ons('ihyq')
        if '%d Q%d' % (year, q) not in s:
            return None
        partes.append('%s t/t' % pct(s['%d Q%d' % (year, q)]))
    if m:
        v = ons_mm(ons('ecy2'), ons_mes(anio_de_mes(m, d), m))
        if v is None:
            return None
        partes.append('%s %s m/m' % (MESES[m - 1].capitalize(), pct(v)))
    return (' · '.join(partes), True) if partes else None


def calc_minoristas_uk(ev, d):
    m, y = mes_esperado(ev, d, retraso_dias_corte=0)
    v = ons_mm(ons('j5ek'), ons_mes(y, m))
    return ('%s m/m' % pct(v), True) if v is not None else None


# ---------- Australia (ABS, sin clave) ----------
def abs_serie(flow, key, desde):
    url = 'https://data.api.abs.gov.au/rest/data/%s/%s?startPeriod=%s&dimensionAtObservation=AllDimensions&format=jsondata' % (flow, key, desde)
    req = urllib.request.Request(url, headers={'User-Agent': 'cdb-actuales', 'Accept': 'application/vnd.sdmx.data+json'})
    with urllib.request.urlopen(req, timeout=40) as r:
        j = json.loads(r.read().decode('utf-8'))
    data = j.get('data', j)
    st = data.get('structure') or (data.get('structures') or [{}])[0] or j.get('structure')
    dims = st['dimensions']['observation']
    ti = next(i for i, dd in enumerate(dims) if dd['id'] == 'TIME_PERIOD')
    tiempos = [v['id'] for v in dims[ti]['values']]
    out = {}
    for k, v in data['dataSets'][0].get('observations', {}).items():
        out[tiempos[int(k.split(':')[ti])]] = float(v[0])
    return out


def calc_empleo_australia(ev, d):
    m, y = mes_esperado(ev, d, retraso_dias_corte=0)
    k = '%d-%02d' % (y, m)
    desde = '%d-%02d' % ((y - 1, 12) if m == 1 else (y, m - 1))
    e = abs_serie('ABS,LF,1.0.0', 'M3.3.1599.20.AUS.M', desde)
    u = abs_serie('ABS,LF,1.0.0', 'M13.3.1599.20.AUS.M', desde)
    if k not in e or k not in u or _mes_ant(k) not in e:
        return None
    ch = e[k] - e[_mes_ant(k)]
    return 'Empleo %s%s mil\nParo %s%%' % ('+' if ch >= 0 else '−', es_num(abs(ch)), es_num(u[k])), True

# ---------- Resultados de empresas (Alpha Vantage, clave ALPHAVANTAGE_KEY) ----------
AV_KEY = os.environ.get('ALPHAVANTAGE_KEY', '')
AV_MAX = 12      # el plan gratuito permite 25 consultas al día: solo en los barridos y con tope por ejecución


def earn_pendientes(html, cur, hoy):
    """Resultados de EE. UU. de los últimos 3 días sin BPA real y que el bot aún no tiene."""
    have = {(i['d'], i.get('co')) for i in cur.get('items', []) if i.get('co')}
    out = []
    a = html.find('var EARN = [')
    b = html.find('var HOL = [', a)
    for l in html[a:b].split('\n'):
        m = re.match(r"\s*\{ d: '([^']+)', h: '[^']*', s: \d, co: '((?:[^'\\]|\\.)*)', tk: '([^']*)', epsF: '((?:[^'\\]|\\.)*)', epsA: '((?:[^'\\]|\\.)*)'", l)
        if not m:
            continue
        d, co, tk, epsF, epsA = m.groups()
        hd = dt.date.fromisoformat(hoy)
        if epsA or not tk or (d, co) in have or not (hd - dt.timedelta(days=3) <= dt.date.fromisoformat(d) <= hd):
            continue
        out.append({'d': d, 'co': co, 'tk': tk, 'epsF': epsF})
    return out


def eps_es(x):
    return ('−' if x < 0 else '') + ('%.2f' % abs(x)).replace('.', ',') + ' $'


def intentar_earn(e):
    if not AV_KEY:
        return None
    j = http_json('https://www.alphavantage.co/query?function=EARNINGS&symbol=%s&apikey=%s' % (urllib.parse.quote(e['tk']), AV_KEY))
    q = j.get('quarterlyEarnings')
    if not q:
        print('Alpha Vantage sin datos para %s: %s' % (e['tk'], str(j)[:120]), file=sys.stderr)
        return None
    d = dt.date.fromisoformat(e['d'])
    for r in q[:3]:
        try:
            rd = dt.date.fromisoformat(r.get('reportedDate', ''))
            rep = float(r['reportedEPS'])
        except (ValueError, TypeError, KeyError):
            continue
        if abs((rd - d).days) > 1:
            continue
        try:
            est = float(r.get('estimatedEPS'))
        except (ValueError, TypeError):
            est = None
        ref = parse_num(e['epsF']) if e['epsF'] else est
        res = ''
        if ref is not None:
            res = 'up' if rep > ref + 0.005 else 'down' if rep < ref - 0.005 else ''
        item = {'d': e['d'], 'co': e['co'], 'epsA': eps_es(rep), 'res': res, 'fuente': 'Alpha Vantage',
                'cuando': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')}
        if not e['epsF'] and est is not None:
            item['epsF'] = eps_es(est)
        return item
    return None


def barrido_earn(cur):
    html = leer_web()
    hoy = dt.datetime.now(dt.timezone.utc).date().isoformat()
    nuevos = 0
    for e in earn_pendientes(html, cur, hoy)[:AV_MAX]:
        try:
            item = intentar_earn(e)
        except Exception as ex:
            print('Alpha Vantage %s: %s' % (e['tk'], str(ex).replace(AV_KEY or 'x', '***')), file=sys.stderr)
            item = None
        time.sleep(1.5)        # 1 consulta por segundo como máximo
        if item:
            cur.setdefault('items', []).append(item)
            nuevos += 1
            print('NUEVO (resultados):', json.dumps(item, ensure_ascii=False))
    return nuevos

# ---------- EIA (inventarios semanales; clave EIA_KEY) ----------
EIA_KEY = os.environ.get('EIA_KEY', '')


def eia_semanal(serie, ev_date):
    """[(fecha_semana, valor)] más recientes de una serie semanal de la EIA (API v2, ruta seriesid)."""
    if not EIA_KEY:
        print('Sin EIA_KEY: no se pueden leer los inventarios de la EIA', file=sys.stderr)
        return []
    desde = (ev_date - dt.timedelta(days=40)).isoformat()
    q = urllib.parse.urlencode({'api_key': EIA_KEY, 'start': desde})
    j = http_json('https://api.eia.gov/v2/seriesid/%s?%s' % (serie, q))
    datos = [(r['period'][:10], float(r['value'])) for r in (j.get('response') or {}).get('data', []) if r.get('value') not in (None, '')]
    return sorted(datos, reverse=True)


def cambio_semanal(serie, ev_date):
    o = eia_semanal(serie, ev_date)
    if len(o) < 2:
        return None
    sem = dt.date.fromisoformat(o[0][0])
    if not (ev_date - dt.timedelta(days=9) <= sem < ev_date):   # la semana que toca (acaba el viernes anterior)
        return None
    return o[0][1] - o[1][1], o[0][1]


UA_WEB = 'cdb-actuales (cursillodebolsillo.com)'   # sin hacerse pasar por un navegador: estas fuentes responden igual


def texto_web(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA_WEB, 'Accept': 'text/html,application/json,*/*'})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode('utf-8', 'replace').lstrip('\ufeff')


def crudo_wpsr(d):
    """Cambio semanal del crudo comercial (M barriles), de los archivos que la EIA publica al momento en ir.eia.gov
    (la API tarda horas). Primero psw00.csv (serie WCESTUS1 con fecha de publicación); si no, summary.txt."""
    try:
        filas = [l.split(',') for l in texto_web('https://ir.eia.gov/wpsr/psw00.csv').splitlines()[1:]]
        serie = sorted((f[1], float(f[4]), f[0]) for f in filas if len(f) > 4 and f[3] == 'WCESTUS1' and f[4])
        if len(serie) >= 2 and serie[-1][2] == d.isoformat():
            return (serie[-1][1] - serie[-2][1]) / 1000.0
        if serie:
            print('psw00.csv de la EIA aún publicado el %s' % serie[-1][2], file=sys.stderr)
    except Exception as ex:
        print('psw00.csv de la EIA: %s' % ex, file=sys.stderr)
    t = re.sub(r'\s+', ' ', texto_web('https://ir.eia.gov/wpsr/summary.txt'))
    m = re.search(r'(?i)commercial crude oil inventories \(excluding[^)]*\) (increased|decreased|were unchanged|remained unchanged)'
                  r'(?: by)?(?: ([\d.]+) million barrels)?', t)
    w = re.search(r'week ending ([A-Z][a-z]+ \d{1,2}, \d{4})', t)
    if not m or not w:
        return None
    semana = dt.datetime.strptime(w.group(1), '%B %d, %Y').date()
    if not (2 <= (d - semana).days <= 8):
        print('Resumen de la EIA aún con la semana del %s' % semana, file=sys.stderr)
        return None
    v = float(m.group(2) or 0)
    return -v if m.group(1).lower() == 'decreased' else v


def gas_wngsr(d):
    """Cambio semanal del gas almacenado (Bcf, 48 estados) del JSON del informe semanal de la EIA, al momento."""
    j = json.loads(texto_web('https://ir.eia.gov/ngs/wngsr.json'))
    pub = dt.datetime.strptime(j['release_date'][:11], '%Y-%b-%d').date()
    if pub != d:
        print('Informe de gas de la EIA aún del %s' % pub, file=sys.stderr)
        return None
    s48 = next(x for x in j['series'] if x['series_id'].lower().startswith('png.nw2_epg0_swo_r48'))
    return float(s48['calculated']['net_change'])


def crudo_overview(d):
    """Cambio semanal del crudo comercial (M barriles) de la tabla 1 del informe (overview.pdf de ir.eia.gov), que se
    cuelga a la hora de publicación. Probado el 17/12 con el informe del 16/12: −2,1, igual que la API."""
    t = texto_pdf(http_bytes('https://ir.eia.gov/wpsr/overview.pdf'))
    w = re.search(r'Week Ending (\d{1,2})/(\d{1,2})/(\d{4})', t)
    if not w:
        return None
    semana = dt.date(int(w.group(3)), int(w.group(1)), int(w.group(2)))
    if not (2 <= (d - semana).days <= 8):
        print('overview.pdf de la EIA aún con la semana del %s' % semana, file=sys.stderr)
        return None
    m = re.search(r'Commercial \(Excluding SPR\)\d?\s+[\d,.]+\s+[\d,.]+\s+(-?[\d.]+)', t)
    return float(m.group(1)) if m else None


def calc_crudo(ev, d):
    ch = None
    for fuente in (crudo_overview, crudo_wpsr):
        try:
            ch = fuente(d)
        except Exception as ex:
            print('%s: %s' % (fuente.__name__, ex), file=sys.stderr)
        if ch is not None:
            break
    if ch is None:
        r = cambio_semanal('PET.WCESTUS1.W', d)       # miles de barriles, sin la reserva estratégica (API, va con retraso)
        if not r:
            return None
        ch = r[0] / 1000.0
    # Un descenso de inventarios es lo "mejor" para el precio del crudo (criterio que ya usa la página).
    return '%s%s M barriles' % ('+' if ch >= 0 else '−', es_num(abs(ch))), False


def calc_gas(ev, d):
    v = None
    try:
        v = gas_wngsr(d)
    except Exception as ex:
        print('JSON de gas de la EIA: %s' % ex, file=sys.stderr)
    if v is None:
        r = cambio_semanal('NG.NW2_EPG0_SWO_R48_BCF.W', d)   # Bcf, 48 estados (API, va con retraso)
        if not r:
            return None
        v = r[0]
    return '%s%d Bcf' % ('+' if v >= 0 else '−', round(abs(v))), False


# ---------- Fuentes rápidas de EE. UU. (17-12-2026) ----------
# FRED tiene las ventas minoristas y la producción industrial unos minutos después; el Census y la Fed las cuelgan a
# la hora exacta (comprobado el 16/12: 14:30:02 y 15:15:14 de España). Se leen primero y FRED queda de respaldo.
MONTHS_EN = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
             'November', 'December']


def http_bytes(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA_WEB}), timeout=40) as r:
        return r.read()


def texto_pdf(b, paginas=1):
    import io
    from pypdf import PdfReader
    return re.sub(r'\s+', ' ', ' '.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(b)).pages[:paginas]))


def texto_html(b):
    t = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', b.decode('utf-8', 'replace'), flags=re.S)
    t = re.sub(r'<[^>]+>', ' ', t).replace('&nbsp;', ' ').replace('&ndash;', '-')
    return re.sub(r'\s+', ' ', t)


def _signo_pct(texto):
    """'up 0.4 percent' → 0.4; 'down 0.2 percent' → −0.2; 'virtually unchanged' → 0."""
    if 'unchanged' in texto:
        return 0.0
    x = re.search(r'(up|down) ([\d.]+) percent', texto)
    if not x:
        raise ValueError('cambio no reconocido: %s' % texto[:80])
    return float(x.group(2)) * (-1 if x.group(1) == 'down' else 1)


def minoristas_census(month, year):
    t = texto_pdf(http_bytes('https://www.census.gov/retail/marts/www/marts_current.pdf'))
    mes = MONTHS_EN[month - 1]
    m = re.search(r'sales for %s %d, adjusted for seasonal variation.*?were \$[\d,.]+ billion, (.*?) from the previous '
                  r'month, .*?(up|down) ([\d.]+) percent \([^)]*\) from %s %d' % (mes, year, mes, year - 1), t)
    if not m:
        return None
    aa = float(m.group(3)) * (-1 if m.group(2) == 'down' else 1)
    return '%s m/m · %s a/a' % (pct(_signo_pct(m.group(1))), pct(aa, False)), True


_IP_SUBE = ('rose', 'increased', 'edged up', 'ticked up', 'advanced', 'moved up', 'jumped', 'climbed', 'gained')
_IP_BAJA = ('fell', 'decreased', 'edged down', 'ticked down', 'declined', 'moved down', 'dropped')


def ip_fed(month, year):
    t = texto_html(http_bytes('https://www.federalreserve.gov/releases/g17/current/default.htm'))
    mes = MONTHS_EN[month - 1]
    verbos = '|'.join(_IP_SUBE + _IP_BAJA)
    m = re.search(r'Industrial production \(IP\) (was unchanged|(?:%s) ([\d.]+) percent) in %s' % (verbos, mes), t)
    a = re.search(r'total IP in %s was ([\d.]+) percent (above|below) its year-earlier level' % mes, t)
    if not m or not a:
        return None
    mm = 0.0 if m.group(1) == 'was unchanged' else float(m.group(2)) * (-1 if m.group(1).startswith(_IP_BAJA) else 1)
    aa = float(a.group(1)) * (-1 if a.group(2) == 'below' else 1)
    return '%s m/m · %s a/a' % (pct(mm), pct(aa, False)), True


def con_respaldo(rapida, serie):
    def f(month, year):
        try:
            r = rapida(month, year)
            if r:
                return r
        except Exception as ex:
            print('%s: %s (se usa FRED)' % (rapida.__name__, ex), file=sys.stderr)
        return fred_month_event(serie)(month, year)
    return f


# ---------- Fuentes originales (17-12-2026): la cifra a la hora de publicación ----------
# FRED es una copia: se actualiza minutos u horas después del organismo que publica el dato. Estas funciones leen
# al organismo original; si fallan o aún tienen el mes anterior, devuelven None y se usa FRED como antes.
def primero(*fns):
    """Prueba las funciones en orden (con los mismos argumentos) y se queda con la primera que dé cifra."""
    def f(*args):
        for fn in fns:
            try:
                r = fn(*args)
                if r:
                    return r
            except Exception as ex:
                print('%s: %s' % (getattr(fn, '__name__', 'fuente'), ex), file=sys.stderr)
        return None
    return f


def _num(x):
    return float(x.replace(',', ''))


def _census_viviendas(month, year, clave):
    """(nivel en miles, variación mensual %) de permisos o inicios, del PDF del Census (8:30 de Nueva York)."""
    t = texto_pdf(http_bytes('https://www.census.gov/construction/nrc/pdf/newresconst.pdf'))
    mes = MONTHS_EN[month - 1]
    if not re.search(r'NEW RESIDENTIAL CONSTRUCTION %s %d' % (mes.upper(), year), t):
        return None
    frase = {'permisos': r'authorized by building permits in %s were at a seasonally adjusted annual rate of ([\d,]+)',
             'inicios': r'housing starts in %s were at a seasonally adjusted annual rate of ([\d,]+)'}[clave] % mes
    m = re.search(frase + r'\. This is (?:([\d.]+) percent (?:\([^)]*\)\*? )?(above|below)|(virtually unchanged|unchanged))', t, re.I)
    if not m:
        return None
    var = 0.0 if m.group(4) else float(m.group(2)) * (-1 if m.group(3) == 'below' else 1)
    return _num(m.group(1)) / 1000.0, var


def viviendas_nivel(clave):
    def f(month, year, d):
        r = _census_viviendas(month, anio_de_mes(month, d), clave)
        return (millones(r[0]), True) if r else None
    f.__name__ = 'census_%s_nivel' % clave
    return f


def viviendas_var(clave):
    def f(month, year, d):
        r = _census_viviendas(month, anio_de_mes(month, d), clave)
        return (pct(r[1]), True) if r else None
    f.__name__ = 'census_%s_var' % clave
    return f


def _verbo_pct(verbo, num):
    if verbo in ('decreased', 'fell', 'declined'):
        return -float(num)
    return float(num)


def duraderos_census(month, year, d):
    t = texto_pdf(http_bytes('https://www.census.gov/manufacturing/m3/adv/pdf/durgd.pdf'))
    mes = MONTHS_EN[month - 1]
    m = re.search(r'New orders for manufactured durable goods in %s,.*?(increased|decreased) \$[\d.]+ billion or ([\d.]+) percent' % mes, t)
    if not m:
        return None
    act = pct(_verbo_pct(m.group(1), m.group(2))) + ' m/m'
    x = re.search(r'Excluding transportation, new orders (increased|decreased) ([\d.]+) percent', t)
    if x:
        act += '\nSin transporte %s m/m' % pct(_verbo_pct(x.group(1), x.group(2)))
    return act, True


def balanza_census(month, year, d):
    t = texto_pdf(http_bytes('https://www.census.gov/foreign-trade/Press-Release/current_press_release/ft900.pdf'))
    m = re.search(r'goods and services (deficit|surplus) was \$([\d.]+) billion in %s' % MONTHS_EN[month - 1], t)
    if not m:
        return None
    v = float(m.group(2)) * 1000 * (-1 if m.group(1) == 'deficit' else 1)
    return mil_m_dolares(v), True


def jolts_bls(month, year, d):
    y = anio_de_mes(month, d)
    s = bls_series(['JTS000000000000000JOL'], y)['JTS000000000000000JOL']
    v = s.get((y, month))
    return (millones(v), True) if v is not None else None


def eci_bls(ev, d):
    q = trimestre_in(ev)
    if not q:
        return None
    y = d.year - 1 if q == 4 and d.month <= 3 else d.year
    body = json.dumps({'seriesid': ['CIU1010000000000I'], 'startyear': str(y - 1), 'endyear': str(y),
                       'registrationkey': BLS_KEY}).encode()
    j = http_json('https://api.bls.gov/publicAPI/v2/timeseries/data/', body)
    datos = {(int(x['year']), x['period']): float(x['value']) for x in j['Results']['series'][0]['data']}
    act, ant = datos.get((y, 'Q%02d' % q)), datos.get((y if q > 1 else y - 1, 'Q%02d' % (q - 1 if q > 1 else 4)))
    if act is None or not ant:
        return None
    return pct((act / ant - 1) * 100) + ' t/t', False


_ESTIMACION = (('avance', 'advance'), ('1.ª', 'advance'), ('2.ª', 'second'), ('3.ª', 'third'))
_TRIM_EN = {1: 'first', 2: 'second', 3: 'third', 4: 'fourth'}


def pib_bea(ev, d):
    """PIB real de la web del BEA (8:30 de Nueva York). Solo si el evento dice qué estimación es y la web la tiene."""
    q = trimestre_in(ev)
    est = next((en for es, en in _ESTIMACION if es in ev), None)
    if not q or not est:
        return None
    t = texto_html(http_bytes('https://www.bea.gov/data/gdp/gross-domestic-product'))
    m = re.search(r'Real gross domestic product \(GDP\) (increased|decreased) at an annual rate of ([\d.]+) percent in the '
                  r'%s quarter of (\d{4}).{0,120}?according to the (advance|second|third) estimate' % _TRIM_EN[q], t)
    if not m or m.group(4) != est:
        return None
    act = 'PIB %s anualizado' % pct(_verbo_pct(m.group(1), m.group(2)))
    resto = calc_pib(ev, d) if ('PCE' in ev and month_in(ev)) else None    # el PCE, de FRED (si ya está)
    if resto and '\n' in resto[0]:
        act += resto[0][resto[0].index('\n'):]
    return act, True


def empire_nyfed(ev, d):
    m = month_in(ev) or d.month
    t = http_bytes('https://www.newyorkfed.org/medialibrary/media/survey/empire/data/esms_seasonallyadjusted_diffusion.csv').decode('utf-8-sig')
    filas = [l.split(',') for l in t.strip().splitlines()]
    col = filas[0].index('GACDISA')
    ult = filas[-1]
    if int(ult[0][5:7]) != m or int(ult[0][:4]) != anio_de_mes(m, d):
        return None
    return _signo(float(ult[col])), True


_FRAC = {'': 0.0, '1/4': 0.25, '1/2': 0.5, '3/4': 0.75}


def _tipo(txt):
    m = re.match(r'(\d+)(?:-(\d/\d))?$', txt)
    return int(m.group(1)) + _FRAC[m.group(2) or '']


def fed_comunicado(d):
    """Decisión de la Fed del comunicado oficial (RSS de la Fed y página del comunicado), al momento."""
    rss = http_bytes('https://www.federalreserve.gov/feeds/press_monetary.xml').decode('utf-8-sig')
    for it in re.findall(r'<item>(.*?)</item>', rss, re.S):
        if 'issues FOMC statement' not in it:
            continue
        f = re.search(r'<pubDate>(?:<!\[CDATA\[)?\s*\w{3}, (\d{1,2} \w{3} \d{4})', it)
        if not f or dt.datetime.strptime(f.group(1), '%d %b %Y').date() != d:
            return None
        link = re.sub(r'<!\[CDATA\[|\]\]>', '', re.search(r'<link>(.*?)</link>', it, re.S).group(1)).strip()
        t = texto_html(http_bytes(link))
        m = re.search(r'target range for the federal funds rate (?:by [\d/]+ percentage points? )?(?:at|to) ([\d/-]+) to ([\d/-]+) percent', t)
        if not m:
            return None
        lo, hi = _tipo(m.group(1)), _tipo(m.group(2))
        return 'Tipos %s–%s%%' % (('%.2f' % lo).replace('.', ','), ('%.2f' % hi).replace('.', ',')), None
    return None


def empleo_australia_web(ev, d):
    m_, y = mes_esperado(ev, d, retraso_dias_corte=0)
    t = texto_html(http_bytes('https://www.abs.gov.au/statistics/labour/employment-and-unemployment/labour-force-australia/latest-release'))
    if not re.search(r'in %s %d' % (MONTHS_EN[m_ - 1], y), t):
        return None
    e = re.search(r'Employed people ([\d,]+) ([\d,]+) (-?[\d,]+)', t)
    u = re.search(r'Unemployment rate ([\d.]+) ?% ([\d.]+) ?%', t)
    if not e or not u:
        return None
    ch = _num(e.group(3)) / 1000.0
    return 'Empleo %s%s mil\nParo %s%%' % ('+' if ch >= 0 else '−', es_num(abs(ch)), es_num(float(u.group(2)))), True


# ---------- Bancos centrales (17-12-2026): el comunicado oficial, al momento ----------
def _tipo_txt(v):
    return es_num(v, 2) + '%'


def boe_decision(ev, d):
    """Banco de Inglaterra: resumen de política monetaria del mes (web del BoE), solo si se publicó ese día."""
    url = 'https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/%d/%s-%d' % (d.year, MONTHS_EN[d.month - 1].lower(), d.year)
    t = texto_html(http_bytes(url))
    f = re.search(r'Published on (\d{1,2} \w+ \d{4})', t)
    if not f or dt.datetime.strptime(f.group(1), '%d %B %Y').date() != d:
        return None
    m = re.search(r'voted by (?:a majority of [\d-]+|[\d-]+) to (maintain|increase|reduce|cut|raise|lower) Bank Rate'
                  r'(?: by [\d.]+ percentage points?)?,? (?:at|to) ([\d.]+)%', t)
    if not m:
        return None
    return 'Tipos ' + _tipo_txt(float(m.group(2))), None


_ECB_LISTA = 'https://www.ecb.europa.eu/press/govcdec/mopo/%d/html/index_include.en.html'   # lista del año (la página principal la carga con JS)


def bce_decision(ev, d):
    """BCE: comunicado «Monetary policy decisions» del día (enlace ecb.mpAAMMDD~…), por la lista oficial o el RSS."""
    clave = 'ecb.mp%s' % d.strftime('%y%m%d')
    enlace = None
    for fuente in (_ECB_LISTA % d.year, 'https://www.ecb.europa.eu/rss/press.html'):
        try:
            html = http_bytes(fuente).decode('utf-8', 'replace')
        except Exception as ex:
            print('BCE %s: %s' % (fuente, ex), file=sys.stderr)
            continue
        m = re.search(r'(?:https://www\.ecb\.europa\.eu)?/+press/pr/date/\d{4}/html/%s~[0-9a-f]+\.en\.html' % re.escape(clave), html)
        if m:
            enlace = 'https://www.ecb.europa.eu/' + re.sub(r'^(?:https://www\.ecb\.europa\.eu)?/+', '', m.group(0))
            break
    if not enlace:
        return None
    t = texto_html(http_bytes(enlace))
    m = re.search(r'deposit facility, the main refinancing operations? and the marginal lending facility will '
                  r'(?:remain unchanged at|be (?:\w+ )?(?:increased|decreased|reduced|raised|lowered|cut) to) '
                  r'(-?[\d.]+) ?%, (-?[\d.]+) ?% and (-?[\d.]+) ?%', t)
    if not m:
        return None
    return 'Depósito %s\nRefinanciación %s' % (_tipo_txt(float(m.group(1))), _tipo_txt(float(m.group(2)))), None


_BOJ_MES = ['Jan.', 'Feb.', 'Mar.', 'Apr.', 'May', 'June', 'July', 'Aug.', 'Sept.', 'Oct.', 'Nov.', 'Dec.']


def boj_decision(ev, d):
    """Banco de Japón: «Statement on Monetary Policy» (o «Change in the Guideline…») del día, PDF de la web del BoJ."""
    base = 'https://www.boj.or.jp'
    html = http_bytes(base + '/en/mopo/mpmdeci/state_%d/index.htm' % d.year).decode('utf-8', 'replace')
    fecha = '%s %d, %d' % (_BOJ_MES[d.month - 1], d.day, d.year)
    filas = re.findall(r'<tr.*?</tr>', html, re.S)
    pdf = None
    for fila in filas:
        if fecha in re.sub(r'\s+', ' ', fila.replace('&nbsp;', ' ')) and re.search(r'Statement on Monetary Policy|Change in the Guideline for Money Market Operations', fila) \
                and '(Reference)' not in fila:
            m = re.search(r'href="([^"]+\.pdf)"', fila)
            if m:
                pdf = m.group(1) if m.group(1).startswith('http') else base + m.group(1)
                break
    if not pdf:
        return None
    t = texto_pdf(http_bytes(pdf), 2)
    m = re.search(r'uncollateralized overnight call rate to remain at around ([\d.]+) percent', t)
    if not m:
        return None
    return 'Tipos ' + _tipo_txt(float(m.group(1))), None


# ---------- Fuentes oficiales gratuitas añadidas el 11-12-2026 ----------
def _signo(x, dec=1):
    return ('+' if x >= 0 else '−') + es_num(abs(x), dec)


def ine_serie(cod, n=3):
    """[(año, periodo, valor)] de una serie del INE (API JSON, sin clave)."""
    req = urllib.request.Request('https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/%s?nult=%d' % (cod, n),
                                 headers={'User-Agent': 'cdb-actuales (cursillodebolsillo.com)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        j = json.loads(r.read().decode('utf-8'))
    return [(d['Anyo'], d['FK_Periodo'], d['Valor']) for d in j.get('Data', []) if d.get('Valor') is not None]


def ine_mes(cod, y, m):
    return next((v for a, p, v in ine_serie(cod) if a == y and p == m), None)


def calc_ipc_final_espana(ev, d):
    m, y = mes_esperado(ev, d)
    mm_, aa_, sub = ine_mes('IPC290752', y, m), ine_mes('IPC290750', y, m), ine_mes('IPC292510', y, m)
    if mm_ is None or aa_ is None:
        return None
    act = 'IPC %s m/m · %s a/a' % (pct(mm_), pct(aa_, False).replace('+', ''))
    if sub is not None:
        act += '\nSubyacente %s a/a' % pct(sub, False).replace('+', '')
    return act, False


def calc_epa(ev, d):
    q, y = trimestre_publicado(ev, d)
    # el INE numera los trimestres como periodos 19-22
    v = next((v for a, p, v in ine_serie('EPA423474', 3) if a == y and p == 18 + q), None)
    return ('Paro %s%%' % es_num(v, 2), False) if v is not None else None


def calc_ip_zona_euro(ev, d):
    m, y = mes_esperado(ev, d, retraso_dias_corte=0)
    k = '%d-%02d' % (y, m)
    base = {'geo': 'EA20', 'nace_r2': 'B-D', 'sinceTimePeriod': '%d-01' % (y - 1)}
    mm_ = eurostat_serie('sts_inpr_m', dict(base, s_adj='SCA', unit='PCH_PRE')).get(k)
    aa_ = eurostat_serie('sts_inpr_m', dict(base, s_adj='CA', unit='PCH_SM')).get(k)
    if mm_ is None:
        return None
    act = pct(mm_) + ' m/m'
    if aa_ is not None:
        act += ' · ' + pct(aa_) + ' a/a'
    return act, True


def calc_minoristas_canada(ev, d):
    m, y = mes_esperado(ev, d, retraso_dias_corte=0)
    j = http_json('https://www150.statcan.gc.ca/t1/wds/rest/getDataFromCubePidCoordAndLatestNPeriods',
                  json.dumps([{'productId': 20100056, 'coordinate': '1.1.1.2.0.0.0.0.0.0', 'latestN': 4}]).encode())
    s = {p['refPer'][:7]: float(p['value']) for p in j[0]['object']['vectorDataPoint'] if p.get('value') is not None}
    k = '%d-%02d' % (y, m)
    if k not in s or _mes_ant(k) not in s:
        return None
    return pct((s[k] / s[_mes_ant(k)] - 1) * 100) + ' m/m', True


def calc_duraderos(month, year, d):
    y = anio_de_mes(month, d)
    a, b = obs_mes('DGORDER', month, y), obs_mes('ADXTNO', month, y)
    if not a or not a[1]:
        return None
    act = pct((a[0] / a[1] - 1) * 100) + ' m/m'
    if b and b[1]:
        act += '\nSin transporte %s m/m' % pct((b[0] / b[1] - 1) * 100)
    return act, True


def calc_fed_regional(series):
    """Empire State (Nueva York) y Fed de Filadelfia: índice de condiciones generales (FRED, el mismo día)."""
    def f(ev, d):
        m = month_in(ev) or d.month
        o = fred_obs(series, 3)
        if not o or int(o[0][0][5:7]) != m or int(o[0][0][:4]) != anio_de_mes(m, d):
            return None
        return _signo(o[0][1]), True
    return f


def calc_banco_canada(ev, d):
    """Tipo oficial del Banco de Canadá (API Valet, sin clave). El tipo nuevo entra en vigor al día siguiente de la
    decisión y Valet lo anota con esa fecha: vale cuando ya hay dato posterior a la decisión (suele ser al día siguiente)."""
    j = http_json('https://www.bankofcanada.ca/valet/observations/V39079/json?recent=10')
    obs = sorted((o['d'], float(o['V39079']['v'])) for o in j.get('observations', []) if o.get('V39079', {}).get('v'))
    hoy = next((v for f, v in obs if f > d.isoformat()), None)
    antes = [v for f, v in obs if f <= d.isoformat()]
    if hoy is None or not antes:
        return None
    cambio = round((hoy - antes[-1]) * 100)
    act = es_num(hoy, 2) + '%' + (' (%s%d pb)' % ('+' if cambio > 0 else '−', abs(cambio)) if cambio else '')
    return act, None


def calc_baker_oilprice(ev, d):
    """Baker Hughes, total de EE. UU., vía OilPriceAPI (plan gratuito, secreto OILPRICEAPI_KEY). Respaldo: el plan
    gratuito lo recoge ≈ 1 día tarde y sin el desglose de petróleo; el aviso al momento va por Telegram (/dato)."""
    k = os.environ.get('OILPRICEAPI_KEY', '').strip()
    if not k:
        return None
    req = urllib.request.Request('https://api.oilpriceapi.com/v1/rig-counts/latest',
                                 headers={'Authorization': 'Token ' + k, 'User-Agent': 'cdb-actuales (cursillodebolsillo.com)'})
    with urllib.request.urlopen(req, timeout=40) as r:
        j = json.loads(r.read().decode('utf-8')).get('data') or {}
    if j.get('source_date') != d.isoformat() or j.get('count') is None:
        return None
    return 'Total %d' % int(j['count']), None


def gate():
    """Código 0 solo si hoy hay subasta de letras de EE. UU. o decisión de la Fed en el calendario."""
    html = leer_web()
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    for line in html.splitlines():
        if line.lstrip().startswith("{ d: '%s'" % today) and ', p:' not in line and ("k: 'auction'" in line or "k: 'fed'" in line):
            return 0
    return 1


# (texto que debe contener el evento, función(mes, año, fecha_evento), necesita_mes, tolerancia para "igual")
HANDLERS = [
    ('Precios de producción (PPI)', lambda m, y, d: calc_ppi(m, y), True, 0.05),
    ('IPC de EE. UU.', lambda m, y, d: calc_cpi(m, y), True, 0.05),
    ('Empleo de EE. UU. (NFP)', lambda m, y, d: calc_nfp(m, y), True, 0.5),
    ('Ventas minoristas de EE. UU.', lambda m, y, d: con_respaldo(minoristas_census, 'RSAFS')(m, y), True, 0.05),
    ('Producción industrial de EE. UU.', lambda m, y, d: con_respaldo(ip_fed, 'INDPRO')(m, y), True, 0.05),
    ('Peticiones iniciales de subsidio de desempleo', calc_claims, False, 0.5),
    ('Precios de importación y exportación de EE. UU.', lambda m, y, d: calc_import(m, y), True, 0.05),
    ('Subasta de letras del Tesoro', lambda m, y, d: None, False, 0.05),
    ('Subasta de notas y bonos del Tesoro', lambda m, y, d: None, False, 0.05),
    ('Subasta de bonos del Tesoro', lambda m, y, d: None, False, 0.05),
    ('Decisión de tipos de la Fed', lambda m, y, d: primero(fed_comunicado, calc_fed)(d), False, 0.0),
    ('IPC final de la zona euro', lambda m, y, d: calc_hicp(m, y), True, 0.05),
    # Series de FRED añadidas el 30-10-2026. 'prev' = si el nombre no trae el mes, se usa el mes anterior al del evento.
    # 'ev' = la función recibe el texto del evento (trimestre, semana…). Los más concretos van antes.
    ('Inicios de viviendas, variación mensual', primero(viviendas_var('inicios'), calc_var_mensual('HOUST')), 'prev', 0.05),
    ('Inicios de viviendas', primero(viviendas_nivel('inicios'), calc_nivel_millones('HOUST')), 'prev', 0.0005),
    ('Permisos de construcción, variación mensual', primero(viviendas_var('permisos'), calc_var_mensual('PERMIT')), 'prev', 0.05),
    ('Permisos de construcción', primero(viviendas_nivel('permisos'), calc_nivel_millones('PERMIT')), 'prev', 0.0005),
    ('Ofertas de empleo JOLTS', primero(jolts_bls, calc_jolts), 'prev', 0.005),
    ('Balanza comercial de EE. UU.', primero(balanza_census, calc_balanza), 'prev', 0.05),
    ('Estado mensual del presupuesto de EE. UU.', calc_presupuesto, 'prev', 0.5),
    ('PIB de EE. UU.', primero(pib_bea, calc_pib), 'ev', 0.05),
    ('PIB del 3.er trimestre', primero(pib_bea, calc_pib), 'ev', 0.05),
    ('Índice de costes laborales (ECI)', primero(eci_bls, calc_eci), 'ev', 0.05),
    # EIA: necesitan el secreto EIA_KEY (si falta, se saltan sin error).
    ('Inventarios de crudo de la EIA', calc_crudo, 'ev', 0.05),
    ('Almacenamientos de gas natural de la EIA', calc_gas, 'ev', 0.5),
    # Eurostat y Statistics Canada (sin clave), 19-11-2026.
    ('PIB de la zona euro', calc_pib_eurostat('EA20'), 'ev', 0.05),
    ('PIB de Alemania', calc_pib_eurostat('DE'), 'ev', 0.05),
    ('PIB de Francia', calc_pib_eurostat('FR'), 'ev', 0.05),
    ('PIB de España', calc_pib_eurostat('ES'), 'ev', 0.05),
    ('Paro de la zona euro', calc_paro_eurostat(('EA21', 'EA20', 'EA')), 'ev', 0.05),
    ('IPC adelantado de la zona euro', calc_hicp_avance, 'ev', 0.05),
    ('Empleo de Canadá', calc_empleo_canada, 'ev', 0.5),
    ('IPC de Canadá', calc_ipc_canada, 'ev', 0.05),
    ('PIB mensual de Canadá', calc_pib_mensual_canada, 'ev', 0.05),
    ('PIB de Canadá', calc_pib_mensual_canada, 'ev', 0.05),
    ('IPC del Reino Unido', calc_ipc_uk, 'ev', 0.05),
    ('Mercado laboral del Reino Unido', calc_paro_uk, 'ev', 0.05),
    ('PIB del Reino Unido', calc_pib_uk, 'ev', 0.05),
    ('Ventas minoristas del Reino Unido', calc_minoristas_uk, 'ev', 0.05),
    ('Empleo de Australia', primero(empleo_australia_web, calc_empleo_australia), 'ev', 0.5),
    # Fuentes oficiales gratuitas, 11-12-2026: INE (España), Eurostat, Statistics Canada, FRED, Banco de Canadá.
    ('IPC final de España', calc_ipc_final_espana, 'ev', 0.05),
    ('EPA, paro', calc_epa, 'ev', 0.05),
    ('Producción industrial de la zona euro', calc_ip_zona_euro, 'ev', 0.05),
    ('Ventas minoristas de Canadá', calc_minoristas_canada, 'ev', 0.05),
    ('Pedidos de bienes duraderos de EE. UU.', primero(duraderos_census, calc_duraderos), True, 0.05),
    ('Empire State', primero(empire_nyfed, calc_fed_regional('GACDISA066MSFRBNY')), 'ev', 0.5),
    ('Fed de Filadelfia', calc_fed_regional('GACDFSA066MSFRBPHI'), 'ev', 0.5),
    ('Decisión de tipos del Banco de Canadá', calc_banco_canada, 'ev', 0.0),
    # Bancos centrales por su comunicado oficial, 17-12-2026.
    ('Decisión de tipos del Banco de Inglaterra', boe_decision, 'ev', 0.0),
    ('Decisión de tipos del BCE', bce_decision, 'ev', 0.0),
    ('Decisión de tipos del Banco de Japón', boj_decision, 'ev', 0.0),
    # Baker Hughes por OilPriceAPI (respaldo, llega ≈ 1 día tarde), 14-12-2026.
    ('Baker Hughes', calc_baker_oilprice, 'ev', 0.0),
]


def month_in(ev):
    low = ev.lower()
    for i, m in enumerate(MESES):
        if re.search(r'\b' + m + r'\b', low):
            return i + 1
    return None


def pending_events(html, today):
    out = []
    for line in html.splitlines():
        m = re.match(r"\s*\{ d: '(\d{4}-\d{2}-\d{2})', h: '([^']*)'.*? ev: '((?:[^'\\]|\\.)*)'", line)
        if not m or ', co:' in line:
            continue
        d, h, ev = m.groups()
        if d > today or ', act:' in line:
            continue
        # Ignora lo que lleva más de 3 días sin dato: no gasta consultas del BLS en eventos que no se van a rellenar.
        if (dt.date.fromisoformat(today) - dt.date.fromisoformat(d)).days > 3:
            continue
        fc = re.search(r" fc: '((?:[^'\\]|\\.)*)'", line)
        out.append({'d': d, 'h': h, 'ev': ev.replace("\\'", "'"), 'fc': (fc.group(1) if fc else '').replace('\\n', '\n')})
    return out


def sonda():
    """Modo de prueba: lee el último dato de cada serie y lo guarda en sonda.json (sin claves)."""
    r = {'hecho': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'bls': {}, 'fred': {}, 'calculos': {}}
    year = dt.datetime.now(dt.timezone.utc).year
    ids = ['CUSR0000SA0', 'CUSR0000SA0L1E', 'CUUR0000SA0', 'CUUR0000SA0L1E', 'WPSFD4', 'WPSFD49104', 'WPUFD4', 'WPUFD49104', 'CES0000000001', 'LNS14000000']
    try:
        s = bls_series(ids, year)
        for k, d in s.items():
            ym = latest_month(d)
            r['bls'][k] = {'ultimo': '%s-%02d' % ym if ym else None, 'valor': d.get(ym) if ym else None}
        for nombre, fn in (('IPC', calc_cpi), ('PPI', calc_ppi), ('NFP', calc_nfp)):
            ym = latest_month(s['CUSR0000SA0' if nombre == 'IPC' else 'WPSFD4' if nombre == 'PPI' else 'CES0000000001'])
            try:
                r['calculos'][nombre] = fn(ym[1], year) if ym else None
            except Exception as ex:
                r['calculos'][nombre] = 'ERROR: %s' % ex
    except Exception as ex:
        r['bls']['ERROR'] = str(ex)
    try:
        cand = ['EIUIR', 'EIUIQ', 'EIUSIR', 'EIUSIQ', 'EIUIR10', 'EIUIREXFUELS', 'EIUIR10']
        s2 = bls_series(cand, year)
        r['importacion'] = {}
        for k, d in s2.items():
            ym = latest_month(d)
            if not ym:
                r['importacion'][k] = None
                continue
            r['importacion'][k] = {'ultimo': '%s-%02d' % ym, 'valor': d.get(ym), 'mm': mm(d, ym), 'yy': yy(d, ym), 'mm_previo': mm(d, prev_month(ym)), 'yy_previo': yy(d, prev_month(ym))}
    except Exception as ex:
        r['importacion'] = 'ERROR: %s' % ex
    try:
        r['eurostat'] = {'TOTAL': eurostat_hicp('TOTAL'), 'TOT_X_NRG_FOOD': eurostat_hicp('TOT_X_NRG_FOOD')}
    except Exception as ex:
        r['eurostat'] = 'ERROR: %s' % ex
    try:
        j = http_json('https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr?format=JSON&lang=EN&geo=EA&sinceTimePeriod=2026-08&unit=RCH_A')
        dims = {}
        for dk, dv in j['dimension'].items():
            cat = dv['category']
            dims[dk] = {k: (cat.get('label', {}).get(k, '')[:60]) for k in list(cat['index'])[:12]} if dk not in ('time',) else list(cat['index'])
        cat18 = j['dimension']['coicop18']['category']
        r['eurostat_especiales'] = {k: cat18.get('label', {}).get(k, '')[:80] for k in cat18['index'] if not k.startswith('CP')}
        r['eurostat_minr'] = {'id': j.get('id'), 'size': j.get('size'), 'dims': dims, 'n_valores': len(j.get('value', {}))}
    except Exception as ex:
        r['eurostat_minr'] = 'ERROR: %s' % ex
    try:
        q = urllib.parse.urlencode({'filter': 'security_type:eq:Bill,auction_date:gte:2026-10-12', 'fields': 'auction_date,security_term,high_discnt_rate', 'sort': '-auction_date', 'page[size]': '12'}, safe=':,[]-')
        r['subastas_fiscaldata'] = (http_json('https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/auctions_query?' + q) or {}).get('data')
    except Exception as ex:
        r['subastas_fiscaldata'] = 'ERROR: %s' % ex
    try:
        q = urllib.parse.urlencode({'format': 'json', 'type': 'Bill', 'dateFieldName': 'auctionDate', 'startDate': '2026-10-12', 'endDate': '2026-10-20'})
        j = http_json('https://www.treasurydirect.gov/TA_WS/securities/auctioned?' + q)
        r['subastas_treasurydirect'] = {'n': len(j), 'claves': sorted(j[0].keys()), 'ej': [{k: v for k, v in x.items() if v not in (None, '')} for x in j[-3:]]} if isinstance(j, list) and j else j
    except Exception as ex:
        r['subastas_treasurydirect'] = 'ERROR: %s' % ex
    try:
        r['eia'] = {s: eia_semanal(s, dt.date.today())[:2] for s in ('PET.WCESTUS1.W', 'NG.NW2_EPG0_SWO_R48_BCF.W')}
    except Exception as ex:
        r['eia'] = 'ERROR: %s' % str(ex).replace(EIA_KEY or 'x', '***')
    for sid in ('ICSA', 'RSAFS', 'INDPRO', 'HOUST', 'PERMIT', 'JTSJOL', 'BOPGSTB', 'MTSDS133FMS',
                'A191RL1Q225SBEA', 'PCEPI', 'PCEPILFE', 'ECIALLCIV', 'DFEDTARU'):
        try:
            o = fred_obs(sid, 3)
            r['fred'][sid] = [list(x) for x in o[:2]]
        except Exception as ex:
            r['fred'][sid] = 'ERROR: %s' % str(ex).replace(FRED_KEY or 'x', '***')
    with open(os.path.join(ROOT, 'sonda.json'), 'w', encoding='utf-8') as f:
        json.dump(r, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print(json.dumps(r, ensure_ascii=False, indent=1))


TZ_ES = ZoneInfo('Europe/Madrid')
DEMORA_MIN = 3        # se empieza a buscar el dato 3 minutos después de la hora del evento
VENTANA_MIN = 20      # y se sigue intentando hasta 20 minutos después
ANTELACION_MIN = 12   # el trabajo arranca como mucho 12 minutos antes (el reloj de GitHub se retrasa a veces)
# --una-vez (lo usa el reloj de Cloudflare, que lanza una lectura 1, 5 y 15 minutos después de cada hora con datos):
# una sola pasada, sin esperar dentro de GitHub; si el dato aún no está, lo recoge la lectura siguiente.
UNA_VEZ = '--una-vez' in sys.argv


def hora_evento(e):
    """Instante UTC del evento (las horas del calendario son de España) o None si no tiene hora."""
    if not re.match(r'^\d{1,2}:\d{2}$', e.get('h') or ''):
        return None
    y, mo, d = map(int, e['d'].split('-'))
    hh, mm_ = map(int, e['h'].split(':'))
    return dt.datetime(y, mo, d, hh, mm_, tzinfo=TZ_ES).astimezone(dt.timezone.utc)


def manejador(ev):
    for h in HANDLERS:
        if h[0] in ev:
            return h
    return None


def intentar(e):
    """Busca el dato de un evento. Devuelve el item {d, match, act, res} o None."""
    h = manejador(e['ev'])
    if not h:
        return None
    # Nunca antes de la hora del evento: algunas fuentes (Eurostat, por ejemplo) ya tienen la cifra del avance o
    # la publican antes, y un barrido retrasado de madrugada la cogería horas antes de que salga el dato oficial.
    t = hora_evento(e)
    if t is not None and dt.datetime.now(dt.timezone.utc) < t:
        print('Aún no es la hora:', e['d'], e.get('h'), e['ev'])
        return None
    key, fn, needs_month, tol = h
    month = month_in(e['ev'])
    ev_date = dt.date.fromisoformat(e['d'])
    if needs_month == 'prev' and not month:
        month = 12 if ev_date.month == 1 else ev_date.month - 1
    if needs_month is True and not month:
        return None
    try:
        if key.startswith('Subasta'):
            res = calc_subasta(e['ev'], ev_date)
        elif needs_month == 'ev':
            res = fn(e['ev'], ev_date)
        else:
            res = fn(month, ev_date.year, ev_date)
    except Exception as ex:
        print('ERROR en %s: %s' % (e['ev'], ex), file=sys.stderr)
        return None
    if not res:
        print('Sin dato todavía:', e['d'], e['ev'])
        return None
    act, higher_better = res
    # 'dir': qué es mejor en este dato (alto/bajo); lo usa el aviso de Telegram para comparar con el anterior
    return {'d': e['d'], 'match': e['ev'], 'act': act, 'res': res_from(act, e['fc'], higher_better, tol),
            'dir': {True: 'alto', False: 'bajo'}.get(higher_better, '')}


def cargar_actuales():
    path = os.path.join(ROOT, 'actuales.json')
    try:
        return path, json.load(open(path, encoding='utf-8'))
    except Exception:
        return path, {'updated': '', 'items': []}


def guardar_actuales(path, cur):
    # la clave «telegram» (avisos ya mandados) la escribe telegram_calendario.py: se conserva la del disco
    try:
        disco = json.load(open(path, encoding='utf-8'))
        if 'telegram' in disco:
            cur['telegram'] = disco['telegram']
    except Exception:
        pass
    cur['updated'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(cur, f, ensure_ascii=False, indent=1)
        f.write('\n')


def subir():
    """Publica ya lo que haya cambiado (la página se actualiza al momento)."""
    sh = os.path.join(ROOT, 'scripts', 'guardar.sh')
    tg = os.path.join(ROOT, 'scripts', 'telegram_calendario.py')
    if os.path.exists(tg) and os.environ.get('GITHUB_ACTIONS') and os.environ.get('TELEGRAM_TOKEN'):
        # aviso en CdB NEWS del dato recién publicado (sin esperar a que termine la franja)
        subprocess.run([sys.executable, tg, 'resultados'], cwd=ROOT, check=False)
    if os.path.exists(sh) and os.environ.get('GITHUB_ACTIONS'):
        subprocess.run(['bash', sh], cwd=ROOT, check=False)


def eventos_pendientes(cur, hoy=None):
    html = leer_web()
    today = hoy or dt.datetime.now(dt.timezone.utc).date().isoformat()
    have = {(i['d'], i['match']) for i in cur.get('items', []) if 'match' in i}
    return [e for e in pending_events(html, today) if (e['d'], e['ev']) not in have]


def debidos_en(eventos, ahora):
    """Eventos con dato automático cuya hora (menos ANTELACION) ya ha llegado.
    No tiene límite por detrás: GitHub retrasa o se salta muchas ejecuciones programadas (en la práctica corre
    una vez por hora, a minutos variables), así que cada ejecución recoge también lo que se quedó atrás.
    El límite de antigüedad lo pone eventos_pendientes (3 días)."""
    out = []
    for e in eventos:
        t = hora_evento(e)
        if t is None or not manejador(e['ev']):
            continue
        if t - dt.timedelta(minutes=ANTELACION_MIN) <= ahora:
            out.append((e, t))
    return out


def ventana():
    """Modo por franjas (cada ejecución programada del día):
    1) intenta una vez todos los eventos con dato automático cuya hora ya pasó (recuperación);
    2) si hay alguno a punto de salir o recién salido (hasta VENTANA_MIN después), espera y reintenta cada 45 s."""
    t0 = time.time()
    path, cur = cargar_actuales()
    intentados = set()
    while True:
        ahora = dt.datetime.now(dt.timezone.utc)
        debidos = debidos_en(eventos_pendientes(cur), ahora)
        if not debidos:
            print('Nada que buscar en esta franja.')
            return
        nuevos = 0
        for e, t in debidos:
            if ahora < t + dt.timedelta(minutes=0 if UNA_VEZ else DEMORA_MIN):
                continue                     # aún no ha salido
            reciente = ahora <= t + dt.timedelta(minutes=VENTANA_MIN)
            clave = (e['d'], e['ev'])
            if clave in intentados and not reciente:
                continue                     # lo atrasado se intenta una sola vez por ejecución
            intentados.add(clave)
            item = intentar(e)
            if item:
                cur.setdefault('items', []).append(item)
                guardar_actuales(path, cur)
                nuevos += 1
                print('NUEVO:', json.dumps(item, ensure_ascii=False))
        if nuevos:
            subir()
            if UNA_VEZ:
                return
            continue            # recalcula qué falta
        if UNA_VEZ:
            print('Lectura hecha; lo que falte lo recoge la lectura siguiente.')
            return
        # ¿Merece la pena esperar? Solo si hay algo que sale en breve o acaba de salir.
        espera = [1 for e, t in debidos if ahora <= t + dt.timedelta(minutes=VENTANA_MIN)]
        if not espera:
            print('Recuperación hecha; nada reciente que esperar.')
            return
        if time.time() - t0 > 28 * 60:
            print('Tiempo máximo de la franja alcanzado.')
            return
        time.sleep(45)


def main():
    if '--gate' in sys.argv:
        sys.exit(gate())
    if '--sonda' in sys.argv:
        return sonda()
    if '--ventana' in sys.argv:
        return ventana()
    # Barrido: prueba todos los eventos pendientes de los últimos días (una o dos veces al día)
    path, cur = cargar_actuales()
    nuevos = 0
    for e in eventos_pendientes(cur):
        item = intentar(e)
        if item:
            cur.setdefault('items', []).append(item)
            nuevos += 1
            print('NUEVO:', json.dumps(item, ensure_ascii=False))
    nuevos += barrido_earn(cur)
    if nuevos:
        guardar_actuales(path, cur)
    print('Eventos nuevos:', nuevos)


if __name__ == '__main__':
    main()
