#!/usr/bin/env python3
"""Avisos del Calendario de la web en el canal de Telegram CdB NEWS, como tarjetas en imagen (sin texto debajo).

  agenda      A las 09:00 (hora de España), de lunes a viernes: los datos ★★★ y ★★ del día, las actas y
              comparecencias de los grandes bancos centrales, los festivos y los resultados de empresas ★★★/★★.
  resultados  Cuando un dato de esos ya tiene valor real (en actuales.json, que rellena el bot de datos reales,
              o escrito a mano en el Calendario), manda su tarjeta: real, previsión y anterior, y un veredicto.

Todo sale de index.html (CAL y EARN) y de actuales.json: no busca nada fuera.
Opciones: --prueba DIR (dibuja las tarjetas en DIR y no envía nada) · --fecha AAAA-MM-DD (hace como si fuera ese día)
          · --forzar (agenda: la manda aunque ya se haya mandado hoy o no sea la hora).
Necesita TELEGRAM_TOKEN y TELEGRAM_CHAT_ID (si faltan, solo se puede usar --prueba). Solo usa Pillow además de
la biblioteca estándar. Estado: telegram_agenda.json y, de los resultados, la clave «telegram» de actuales.json
(así el bot de datos solo hace commit de actuales.json, y solo cuando entra algo nuevo).
"""
import io, json, os, re, sys, time, uuid, urllib.error, urllib.request
import datetime as dt
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def leer_web():
    """index.html sin cifrar (la web va cifrada en el repositorio; la llave está en el secreto CDB_LLAVE)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import web_clave
    return web_clave.leer(os.path.join(ROOT, 'index.html'))

TZ = ZoneInfo('Europe/Madrid')
TOKEN = os.environ.get('TELEGRAM_TOKEN', '').strip()
CHAT = os.environ.get('TELEGRAM_CHAT_ID', '').strip()
EST_AGENDA = os.path.join(ROOT, 'telegram_agenda.json')
ACTUALES = os.path.join(ROOT, 'actuales.json')


def leer_estado_res():
    """Avisos ya mandados: {'enviados': [...], 'ids': {...}} o None si aún no hay estado."""
    try:
        return json.load(open(ACTUALES, encoding='utf-8')).get('telegram')
    except Exception:
        return None


def guardar_estado_res(est):
    try:
        j = json.load(open(ACTUALES, encoding='utf-8'))
    except Exception:
        j = {'updated': '', 'items': []}
    j['telegram'] = est
    with open(ACTUALES, 'w', encoding='utf-8') as fh:
        json.dump(j, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
DIAS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
HORA_AGENDA = 9          # 09:00 de España

# ---------------------------------------------------------------- lectura del calendario

def _js_valor(s, i):
    """Lee un valor JS (cadena '...', número, [..] o {..}) desde s[i]. Devuelve (valor, nuevo_i)."""
    while s[i] in ' \t\r\n':
        i += 1
    c = s[i]
    if c == "'":
        out, i = [], i + 1
        while s[i] != "'":
            if s[i] == '\\':
                n = s[i + 1]
                out.append({'n': '\n', 't': '\t'}.get(n, n))
                i += 2
            else:
                out.append(s[i]); i += 1
        return ''.join(out), i + 1
    if c == '[':
        arr, i = [], i + 1
        while True:
            while s[i] in ' ,\t\r\n':
                i += 1
            if s[i] == ']':
                return arr, i + 1
            v, i = _js_valor(s, i)
            arr.append(v)
    if c == '{':
        return _js_objeto(s, i)
    m = re.match(r'[-\w.]+', s[i:])
    t = m.group(0)
    try:
        v = float(t) if '.' in t else int(t)
    except ValueError:
        v = {'true': True, 'false': False, 'null': None}.get(t, t)
    return v, i + len(t)


def _js_objeto(s, i):
    obj, i = {}, i + 1
    while True:
        while s[i] in ' ,\t\r\n':
            i += 1
        if s[i] == '}':
            return obj, i + 1
        m = re.match(r'(\w+)\s*:', s[i:])
        k = m.group(1)
        v, i = _js_valor(s, i + m.end())
        obj[k] = v


def leer_calendario():
    html = leer_web()
    cal, earn, dest = [], [], None
    for line in html.splitlines():
        t = line.strip()
        if t.startswith('var CAL = ['):
            dest = cal; continue
        if t.startswith('var EARN = ['):
            dest = earn; continue
        if dest is None:
            continue
        if t.startswith('];'):
            dest = None; continue
        if t.startswith('{ d:'):
            try:
                dest.append(_js_objeto(t, 0)[0])
            except Exception as ex:
                print('No entiendo esta línea del calendario:', t[:90], ex, file=sys.stderr)
    return cal, earn


def leer_explicaciones():
    """KIND_X de la web: la explicación corta de cada tipo de dato (la misma que sale en el Calendario)."""
    html = leer_web()
    i = html.find('var KIND_X = {')
    if i < 0:
        return {}
    try:
        return _js_objeto(html, i + len('var KIND_X = '))[0]
    except Exception:
        return {}


def leer_actuales():
    try:
        return json.load(open(os.path.join(ROOT, 'actuales.json'), encoding='utf-8')).get('items', [])
    except Exception:
        return []


# ---------------------------------------------------------------- qué es importante

BANCOS = re.compile(r'Fed\b|BCE|Banco de Inglaterra|Banco de Japón|Powell|Lagarde|FOMC')
CHARLA = re.compile(r'Actas|Acta |Minutas|Comparecencia|Discurso|Conferencia|Rueda de prensa|Testimonio|Habla|Jackson Hole', re.I)


def importante(e):
    if e.get('k') == 'hol':
        return True
    if (e.get('s') or 1) >= 2:
        return True
    if e.get('k') == 'auction' or re.search(r'Subasta|Letras del Tesoro', e.get('ev', '')):
        return True     # bonos y letras del Tesoro de EE. UU.: siempre (lo pidió el usuario)
    ev = e.get('ev', '')
    if 'Baker Hughes' in ev:
        return True     # recuento de plataformas: lo pidió el usuario (se escribe a mano por Telegram)
    return bool(CHARLA.search(ev) and BANCOS.search(ev))


def es_decision(e):
    return e.get('k') in ('cb', 'fed') and 'Decisión de tipos' in e.get('ev', '')


# ---------------------------------------------------------------- valores: filas como en la web

NUM = r'[+−-]?\d[\d.]*(?:,\d+)?'
PER = {'m/m': 'mensual', 'a/a': 'interanual', 't/t': 'trimestral', 'anual': 'interanual', 'mensual': 'mensual'}


def bonito(v):
    """Valor para la tarjeta: abreviaturas en palabras y un espacio antes de %."""
    v = re.sub(r'(\d)%', r'\1 %', str(v))
    v = re.sub(r'\s*m/m\b', ' mensual', v)
    v = re.sub(r'\s*a/a\b', ' interanual', v)
    v = re.sub(r'\s*t/t\b', ' trimestral', v)
    return v.strip()


def filas(valor):
    """Lista de filas {k, lab, per, v} a partir de un texto del calendario (mismo criterio que parseNums de la web)."""
    if isinstance(valor, list):
        out = []
        for r in valor:
            lab = r.get('name') or r.get('lab') or ''
            per = PER.get(r.get('per', ''), r.get('per', ''))
            out.append({'k': (lab + '|' + per).lower(), 'lab': lab, 'per': per, 'v': r.get('v', '')})
        return out
    out, ult_m, u = [], False, 0
    for line in str(valor or '').split('\n'):
        line = line.strip()
        if not line:
            continue
        m = re.match(r'^(.*?)\s*(' + NUM + r'%)\s*m/m(?:\s*·\s*(' + NUM + r'%)\s*a/a)?$', line)
        m2 = re.match(r'^(.*?)\s*(' + NUM + r'%)\s*a/a$', line)
        m3 = re.match(r'^(Sin autos|Grupo de control)\s+(' + NUM + r'%)$', line)
        m4 = re.match(r'^(.*?)\s*(' + NUM + r'%)\s*t/t(?:\s*·\s*(.*))?$', line)
        if m:
            ult_m = True
            out.append({'k': m.group(1).lower() + '|mensual', 'lab': m.group(1), 'per': 'mensual', 'v': m.group(2)})
            if m.group(3):
                out.append({'k': m.group(1).lower() + '|interanual', 'lab': m.group(1), 'per': 'interanual', 'v': m.group(3)})
        elif m2 and m2.group(1):
            out.append({'k': m2.group(1).lower() + '|interanual', 'lab': m2.group(1), 'per': 'interanual', 'v': m2.group(2)})
        elif ult_m and m3:
            out.append({'k': m3.group(1).lower() + '|mensual', 'lab': m3.group(1), 'per': 'mensual', 'v': m3.group(2)})
        elif m4:
            out.append({'k': m4.group(1).lower() + '|trimestral', 'lab': m4.group(1), 'per': 'trimestral', 'v': m4.group(2)})
        else:
            # «Depósito 2,50%», «Tipos 3,75–4,00%», «+2,4 M barriles»: la palabra de delante es la etiqueta
            m5 = re.match(r'^([A-Za-zÁÉÍÓÚáéíóúñÑ][^\d+−-]*?)[:\s]+(' + NUM + r'.*)$', line)
            if m5 and len(m5.group(1)) <= 24:
                out.append({'k': '#' + m5.group(1).lower(), 'lab': m5.group(1), 'per': '', 'v': m5.group(2), 'pos': u})
            else:
                out.append({'k': '#%d' % u, 'lab': '', 'per': '', 'v': line, 'pos': u})
            u += 1
    return out


def num(v):
    m = re.findall(NUM, str(v).replace('−', '-'))
    if not m:
        return None
    t = m[-1] if '–' in str(v) else m[0]      # en un rango (3,75–4,00 %) cuenta el extremo alto
    t = t.replace('.', '').replace(',', '.') if ',' in t else t
    try:
        return float(t.replace('−', '-'))
    except ValueError:
        return None


def ultimo_pct(v):
    """Para los tipos de interés: el último «x,xx%» o rango del texto («Subida de 25 pb a 4,00–4,25%» → 4,00–4,25%)."""
    m = re.findall(r'\d+,\d+(?:–\d+,\d+)?%', str(v))
    return m[-1] if m else str(v)


def tabla(act, fc, prev, decision=False):
    """Filas emparejadas: [{lab, real, fc, prev}] siguiendo las filas del dato real."""
    fa, ff, fp = filas(act), filas(fc), filas(prev)
    if decision:
        for grupo in (fa, ff, fp):
            for r in grupo:
                r['v'] = ultimo_pct(r['v'])
    def buscar(grupo, r, i):
        for x in grupo:
            if x['k'] == r['k']:
                return x['v']
        sueltas = [x for x in grupo if x['k'].startswith('#')]
        if r['k'].startswith('#') and len(sueltas) == len([y for y in fa if y['k'].startswith('#')]):
            pos = [y for y in fa if y['k'].startswith('#')].index(r)
            return sueltas[pos]['v']
        if len(grupo) == 1 and len(fa) == 1:
            return grupo[0]['v']
        return ''
    out = []
    for i, r in enumerate(fa):
        lab = (r['lab'] + ' ' + r['per']).strip() if r['per'] else r['lab']
        out.append({'lab': lab[:1].upper() + lab[1:], 'real': r['v'], 'fc': buscar(ff, r, i), 'prev': buscar(fp, r, i)})
    return out


def comparar(a, b, sube_es_mejor):
    x, y = num(a), num(b)
    if x is None or y is None or sube_es_mejor is None:
        return None
    if abs(x - y) < 1e-9:
        return 'eq'
    return 'up' if (x > y) == sube_es_mejor else 'down'


# ---------------------------------------------------------------- dibujo

BG = '#0e1620'; SURF = '#152230'; FG = '#e5ecf1'; MUT = '#b8c7d2'; LINE = '#2a3a49'
ACC = '#5cc0dc'; UP = '#4cc58a'; UPS = '#153427'; DN = '#ef7f70'; DNS = '#3b1f1c'; AMB = '#e0b04c'; AMS = '#3a2f15'
COL = {'up': (UP, UPS), 'down': (DN, DNS), 'eq': (AMB, AMS), 'sorpresa': (AMB, AMS), 'neutro': (ACC, '#17323f')}
FUENTES = os.path.join(ROOT, 'scripts', 'fuentes')
W = 1080
_cache = {}


def f(peso, t):
    k = (peso, t)
    if k not in _cache:
        _cache[k] = ImageFont.truetype(os.path.join(FUENTES, 'Inter-%s.otf' % peso), t)
    return _cache[k]


def ajustar(d, txt, peso, t, ancho, minimo=20):
    while t > minimo and d.textlength(txt, font=f(peso, t)) > ancho:
        t -= 2
    return f(peso, t)


def partir(d, txt, fuente, ancho):
    palabras, lineas, cur = txt.split(), [], ''
    for p in palabras:
        prueba = (cur + ' ' + p).strip()
        if d.textlength(prueba, font=fuente) <= ancho or not cur:
            cur = prueba
        else:
            lineas.append(cur); cur = p
    if cur:
        lineas.append(cur)
    return lineas


def estrellas(d, x, y, n, t=30):
    import math
    for i in range(3):
        cx, cy, R, r = x + i * (t + 6) + t / 2, y + t / 2, t / 2, t / 4.6
        pts = []
        for j in range(10):
            a = -math.pi / 2 + j * math.pi / 5
            rr = R if j % 2 == 0 else r
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, fill=AMB if i < n else LINE)
    return x + 3 * (t + 6)


def chip(d, x, y, txt, t=26):
    fu = f('SemiBold', t)
    w = d.textlength(txt, font=fu)
    d.rounded_rectangle((x, y, x + w + 28, y + t + 18), (t + 18) // 2, fill=SURF, outline=LINE)
    d.text((x + 14, y + 7), txt, font=fu, fill=ACC)
    return x + w + 40


def flecha(d, x, y, tipo, col, s=30):
    if tipo == 'up':
        d.polygon([(x, y + s), (x + s, y + s), (x + s / 2, y)], fill=col)
    elif tipo == 'down':
        d.polygon([(x, y), (x + s, y), (x + s / 2, y + s)], fill=col)
    elif tipo == 'sorpresa':
        d.rectangle((x + s / 2 - 4, y - 2, x + s / 2 + 4, y + s - 12), fill=col)
        d.rectangle((x + s / 2 - 4, y + s - 6, x + s / 2 + 4, y + s + 2), fill=col)
    elif tipo == 'neutro':
        d.ellipse((x + 4, y + 4, x + s - 4, y + s - 4), fill=col)
    else:
        d.rectangle((x, y + s / 2 - 4, x + s, y + s / 2 + 4), fill=col)


def pie(d, H):
    d.line((48, H - 78, W - 48, H - 78), fill=LINE, width=2)
    d.text((48, H - 58), 'Horas de España', font=f('Regular', 24), fill=MUT)
    d.text((W - 48, H - 58), 'cursillodebolsillo.com', font=f('SemiBold', 24), fill=ACC, anchor='ra')


def lienzo(H):
    im = Image.new('RGB', (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 8), fill=ACC)
    d.text((48, 36), 'CdB NEWS', font=f('Bold', 26), fill=ACC)
    return im, d


def fecha_txt(d_iso):
    x = dt.date.fromisoformat(d_iso)
    return '%s %02d/%02d' % (DIAS[x.weekday()], x.day, x.month)


def chips_de(e):
    return list(e.get('a') or []) or list(e.get('p') or [])


def tarjeta_resultado(cab, etiqueta, titulo, n, chips, veredicto, filas_t, nota='', que_es=''):
    """filas_t: [{lab, real, color, fc, prev}] · veredicto: (tipo, texto)."""
    medir = ImageDraw.Draw(Image.new('RGB', (10, 10)))
    tl = partir(medir, titulo, f('Bold', 48), W - 96)
    cols = [c for c, k in (('Previsión', 'fc'), ('Anterior', 'prev')) if any(r[k] for r in filas_t)]
    nolab = len(filas_t) <= 1 and not any(r['lab'] for r in filas_t)
    nl = partir(medir, nota, f('Regular', 25), W - 96)[:3] if nota else []
    ql = partir(medir, que_es, f('Regular', 26), W - 96 - 64)[:5] if que_es else []
    y_tit = 134
    y_est = y_tit + 60 * len(tl) + 16
    y_ver = y_est + 76
    H = y_ver + 140 + 40 + 130 * len(filas_t) + (16 + 36 * len(nl) if nl else 0) + (40 + 52 + 38 * len(ql) + 26 if ql else 0) + 120
    im, d = lienzo(H)
    d.text((W - 48, 36), cab, font=f('Medium', 26), fill=MUT, anchor='ra')
    d.text((48, 100), etiqueta, font=f('Bold', 24), fill=MUT)
    for i, l in enumerate(tl):
        d.text((48, y_tit + 60 * i), l, font=f('Bold', 48), fill=FG)
    x = estrellas(d, 48, y_est + 7, n) + 24
    for c in chips:
        x = chip(d, x, y_est, c)
    tipo, txt = veredicto
    col, soft = COL[tipo]
    d.rounded_rectangle((48, y_ver, W - 48, y_ver + 110), 24, fill=soft)
    flecha(d, 84, y_ver + 40, tipo, col)
    d.text((136, y_ver + 55), txt, font=ajustar(d, txt, 'Bold', 44, W - 136 - 80), fill=col, anchor='lm')
    y = y_ver + 140
    x0 = 76 if nolab else 420
    x1 = W - 72
    nc = 1 + len(cols)
    cw = (x1 - x0) / nc
    cx = [x0 + i * cw for i in range(nc)]
    for xx, c in zip(cx, ['Real'] + cols):
        d.text((xx, y), c.upper(), font=f('SemiBold', 22), fill=MUT)
    y += 40
    for r in filas_t:
        d.rounded_rectangle((48, y, W - 48, y + 112), 20, fill=SURF, outline=LINE, width=2)
        if not nolab:
            d.text((76, y + 56), r['lab'], font=ajustar(d, r['lab'], 'SemiBold', 30, x0 - 96), fill=FG, anchor='lm')
        c = COL[r['color']][0] if r.get('color') in ('up', 'down', 'eq') else FG
        real = bonito(r['real'])
        d.text((cx[0], y + 56), real, font=ajustar(d, real, 'Bold', 48, cw - 16), fill=c, anchor='lm')
        for xx, k in zip(cx[1:], [('fc' if c_ == 'Previsión' else 'prev') for c_ in cols]):
            v = bonito(r[k]) if r[k] else '—'
            d.text((xx, y + 56), v, font=ajustar(d, v, 'Medium', 32, cw - 16), fill=MUT, anchor='lm')
        y += 130
    for i, l in enumerate(nl):
        d.text((48, y + 10 + 36 * i), l, font=f('Regular', 25), fill=MUT)
    if nl:
        y += 16 + 36 * len(nl)
    if ql:
        y += 30
        alto = 52 + 38 * len(ql) + 26
        d.rounded_rectangle((48, y, W - 48, y + alto), 20, fill='#111d29', outline=LINE, width=2)
        d.text((80, y + 24), 'QUÉ ES', font=f('Bold', 22), fill=ACC)
        for i, l in enumerate(ql):
            d.text((80, y + 62 + 38 * i), l, font=f('Regular', 26), fill=MUT)
    pie(d, H)
    return im


def tarjeta_agenda(d_iso, items):
    """items: [{hora, titulo, s, chips, lineas: [(etiqueta, texto)]}]"""
    medir = ImageDraw.Draw(Image.new('RGB', (10, 10)))
    ancho_txt = W - 48 - 260 - 30
    prep = []
    for it in items:
        tl = partir(medir, it['titulo'], f('Bold', 32), ancho_txt)
        ls = []
        for lab, txt in it['lineas']:
            for j, l in enumerate(partir(medir, txt, f('Medium', 25), W - 48 - 400 - 30)):
                ls.append((lab if j == 0 else '', l))
        alto = 26 + 42 * len(tl) + 56 + 42 * len(ls) + 24
        prep.append((it, tl, ls, alto))
    H = 240 + sum(p[3] + 20 for p in prep) + 110
    im, d = lienzo(H)
    d.text((W - 48, 36), fecha_txt(d_iso), font=f('Medium', 26), fill=MUT, anchor='ra')
    d.text((48, 100), 'AGENDA DE HOY', font=f('Bold', 24), fill=MUT)
    d.text((48, 134), 'Lo que mueve el mercado', font=f('Bold', 48), fill=FG)
    y = 240
    for it, tl, ls, alto in prep:
        d.rounded_rectangle((48, y, W - 48, y + alto), 22, fill=SURF, outline=LINE, width=2)
        d.rounded_rectangle((48, y, 60, y + alto), 6, fill=ACC)
        d.text((88, y + 24), it['hora'], font=ajustar(d, it['hora'], 'Bold', 40, 150), fill=ACC)
        yy = y + 26
        for l in tl:
            d.text((260, yy), l, font=f('Bold', 32), fill=FG)
            yy += 42
        x = estrellas(d, 262, yy + 12, it['s'], 24) + 20
        for c in it['chips']:
            x = chip(d, x, yy + 4, c, 22)
        yy += 56 + 6
        for lab, l in ls:
            if lab:
                d.text((260, yy + 2), lab, font=f('SemiBold', 22), fill=MUT)
            d.text((400, yy), l, font=f('Medium', 25), fill=FG)
            yy += 42
        y += alto + 20
    pie(d, H)
    return im


# ---------------------------------------------------------------- Telegram

def api(metodo, campos, archivo=None):
    if archivo is None:
        data = json.dumps(campos).encode()
        req = urllib.request.Request('https://api.telegram.org/bot%s/%s' % (TOKEN, metodo), data=data,
                                     headers={'Content-Type': 'application/json'})
    else:
        b = uuid.uuid4().hex
        partes = []
        for k, v in campos.items():
            partes.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (b, k, v)).encode())
        nombre, datos = archivo
        partes.append(('--%s\r\nContent-Disposition: form-data; name="photo"; filename="%s"\r\nContent-Type: image/png\r\n\r\n'
                       % (b, nombre)).encode() + datos + b'\r\n')
        partes.append(('--%s--\r\n' % b).encode())
        req = urllib.request.Request('https://api.telegram.org/bot%s/%s' % (TOKEN, metodo), data=b''.join(partes),
                                     headers={'Content-Type': 'multipart/form-data; boundary=%s' % b})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            j = json.load(r)
    except urllib.error.HTTPError as ex:
        j = json.load(ex)
    if not j.get('ok'):
        raise RuntimeError('%s: %s' % (metodo, j.get('description', j)))
    return j['result']


def enviar(im, pie_texto, nombre, prueba):
    buf = io.BytesIO()
    im.save(buf, 'PNG', optimize=True)
    if prueba:
        im.save(os.path.join(prueba, nombre))
        with open(os.path.join(prueba, nombre.rsplit('.', 1)[0] + '.txt'), 'w', encoding='utf-8') as fh:
            fh.write(pie_texto)
        print('PRUEBA:', nombre)
        return None
    # solo la imagen: el usuario no quiere el texto repetido debajo (pie_texto queda para --prueba)
    msg = api('sendPhoto', {'chat_id': CHAT}, (nombre, buf.getvalue()))
    time.sleep(1.2)
    return msg['message_id']


def esc(t):
    return str(t).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


EMO = {'up': '🟢', 'down': '🔴', 'eq': '🟡', 'sorpresa': '🟡', 'neutro': '🔵'}


# ---------------------------------------------------------------- agenda

def hora_earn(e):
    n = (e.get('n') or '').lower()
    if 'antes de la apertura' in n:
        return 'Apertura', 0
    if 'tras el cierre' in n or 'después del cierre' in n:
        return 'Cierre', 1
    return 'Hoy', 2


def agenda(hoy, prueba, forzar):
    try:
        est = json.load(open(EST_AGENDA))
    except Exception:
        est = {}
    ahora = dt.datetime.now(TZ)
    if not forzar and not prueba:
        if est.get('enviada') == hoy:
            print('La agenda de hoy ya está enviada.'); return
        objetivo = ahora.replace(hour=HORA_AGENDA, minute=0, second=0, microsecond=0)
        if ahora < objetivo - dt.timedelta(minutes=40):
            print('Demasiado pronto (será la ejecución del otro horario).'); return
        if ahora > objetivo + dt.timedelta(hours=3):
            print('Demasiado tarde para la agenda de hoy.'); return
        if ahora < objetivo:
            time.sleep((objetivo - ahora).total_seconds())
    cal, earn = leer_calendario()
    completar_anterior(cal, leer_actuales())
    items = []
    for e in sorted([e for e in cal if e.get('d') == hoy and importante(e)], key=lambda e: (e.get('h') or '99')):
        lineas = []
        if e.get('k') == 'hol':
            hora = 'Festivo'
        else:
            hora = e.get('h') if re.match(r'^\d{1,2}:\d{2}$', e.get('h') or '') else 'Hoy'
        prev = ' · '.join(bonito(r['v'] if not r['lab'] else (r['lab'] + ' ' + r['per']).strip() + ' ' + r['v'])
                          for r in filas(e.get('prev')))
        fc = ' · '.join(bonito(r['v'] if not r['lab'] else (r['lab'] + ' ' + r['per']).strip() + ' ' + r['v'])
                        for r in filas(e.get('fc')))
        if prev:
            lineas.append(('Anterior', prev))
        if fc:
            lineas.append(('Previsión', fc))
        nota = (e.get('n') or '').split('. ')[0].rstrip('.')
        if nota and (e.get('k') in ('cb', 'fed', 'hol')) and len(nota) <= 110:
            lineas.append(('Nota', nota))
        items.append({'hora': hora, 'titulo': e['ev'], 's': e.get('s') or 1, 'chips': chips_de(e), 'lineas': lineas})
    emp = sorted([e for e in earn if e.get('d') == hoy and (e.get('s') or 1) >= 2], key=lambda e: hora_earn(e)[1])
    for e in emp:
        lineas = []
        if e.get('epsF'):
            lineas.append(('Previsión', 'BPA ' + bonito(e['epsF'])))
        items.append({'hora': hora_earn(e)[0], 'titulo': 'Resultados de %s (%s)' % (e['co'], e.get('tk', '')),
                      's': e.get('s') or 1, 'chips': [], 'lineas': lineas})
    if not items:
        print('Hoy no hay nada importante en el Calendario: no mando agenda.')
        if not prueba:
            est['enviada'] = hoy
            json.dump(est, open(EST_AGENDA, 'w'), ensure_ascii=False, indent=1)
        return
    im = tarjeta_agenda(hoy, items)
    txt = ['📅 <b>Agenda de hoy · %s</b>' % fecha_txt(hoy).lower()]
    for it in items:
        txt.append('%s %s · %s' % ('⭐' * it['s'], esc(it['hora']), esc(it['titulo'])))
    txt.append('Horas de España · <a href="https://cursillodebolsillo.com/#calendario">Calendario</a>')
    mid = enviar(im, '\n'.join(txt), 'agenda_%s.png' % hoy, prueba)
    if not prueba:
        est.update({'enviada': hoy, 'id': mid})
        json.dump(est, open(EST_AGENDA, 'w'), ensure_ascii=False, indent=1)
    print('Agenda enviada con %d entradas.' % len(items))


# ---------------------------------------------------------------- resultados

def veredicto_dato(e, act, res, sube):
    fc, prev = e.get('fc'), e.get('prev')
    if es_decision(e):
        a, p = num(ultimo_pct(filas(act)[0]['v'] if filas(act) else act)), num(ultimo_pct(filas(prev)[0]['v'] if filas(prev) else prev))
        accion = 'Mantiene los tipos' if a is None or p is None or abs(a - p) < 1e-9 else ('Sube los tipos' if a > p else 'Baja los tipos')
        if fc:
            esperado = num(ultimo_pct(filas(fc)[0]['v'] if filas(fc) else fc))
            if esperado is not None and a is not None and abs(esperado - a) > 1e-9:
                return ('sorpresa', 'Sorpresa: ' + accion[0].lower() + accion[1:])
            return ('neutro', accion + ', como se esperaba')
        return ('neutro', accion)
    t = tabla(act, fc, prev)
    if fc:
        r = res or (comparar(t[0]['real'], t[0]['fc'], sube) if t else None)
        return {'up': ('up', 'Mejor de lo esperado'), 'down': ('down', 'Peor de lo esperado'),
                'eq': ('eq', 'En línea con lo esperado')}.get(r, ('neutro', 'Dato publicado'))
    r = res or (comparar(t[0]['real'], t[0]['prev'], sube) if t else None)
    return {'up': ('up', 'Mejor que el dato anterior'), 'down': ('down', 'Peor que el dato anterior'),
            'eq': ('eq', 'Igual que el dato anterior')}.get(r, ('neutro', 'Dato publicado'))


def tarjeta_dato(e, act, res, sube):
    dec = es_decision(e)
    ver = veredicto_dato(e, act, res, sube)
    t = tabla(act, e.get('fc'), e.get('prev'), dec)
    for r in t:
        if dec:
            r['color'] = 'eq' if ver[0] == 'sorpresa' else None
            continue
        # cada fila se compara con su previsión o, si el dato no tiene previsión, con su anterior
        # (si el dato tiene previsión, solo se pintan las filas con previsión: mismo criterio que el veredicto)
        base = 'fc' if e.get('fc') else 'prev'
        if not r[base]:
            r['color'] = None
        elif sube is not None:
            r['color'] = comparar(r['real'], r[base], sube)
        else:   # sin saber qué es mejor: solo se pinta con el veredicto la fila con la que se ha decidido
            r['color'] = res if res in ('up', 'down') and r is t[0] else None
    cab = fecha_txt(e['d']) + (' · ' + e['h'] if re.match(r'^\d{1,2}:\d{2}$', e.get('h') or '') else '')
    etiqueta = 'DECISIÓN DE TIPOS' if dec else 'DATO PUBLICADO'
    nota = ''
    if dec and e.get('n'):
        nota = e['n'].split('. ')[0].rstrip('.') + '.'
    if e.get('x'):
        que_es = e['x']
    elif dec:
        que_es = ('El banco central fija el precio del dinero. Subir los tipos (o un tono más duro) suele pesar sobre '
                  'la bolsa y el oro y subir su divisa; bajarlos, lo contrario.')
    else:
        que_es = leer_explicaciones().get(e.get('k'), '')
    im = tarjeta_resultado(cab, etiqueta, e['ev'], e.get('s') or 1, chips_de(e), ver, t, nota, que_es)
    txt = ['📊 <b>%s</b> %s' % (esc(e['ev']), '⭐' * (e.get('s') or 1)), '%s %s' % (EMO[ver[0]], esc(ver[1]))]
    for r in t:
        extra = ' · '.join(x for x in (('previsión ' + bonito(r['fc'])) if r['fc'] else '',
                                       ('anterior ' + bonito(r['prev'])) if r['prev'] else '') if x)
        txt.append('%s%s%s' % ((esc(r['lab']) + ': ') if r['lab'] else '', esc(bonito(r['real'])), (' (' + esc(extra) + ')') if extra else ''))
    return im, '\n'.join(txt)


def tarjeta_empresa(e, eps, res):
    F_, A = num(e.get('epsF')), num(eps)
    dif = ''
    if F_ and A is not None:
        dif = ' (%+.1f %%)' % ((A - F_) / abs(F_) * 100)
        dif = dif.replace('.', ',').replace('-', '−')
    if not res and F_ is not None and A is not None:
        res = 'eq' if abs(A - F_) < 1e-9 else ('up' if A > F_ else 'down')
    ver = {'up': ('up', 'Mejor de lo esperado' + dif), 'down': ('down', 'Peor de lo esperado' + dif),
           'eq': ('eq', 'En línea con lo esperado')}.get(res, ('neutro', 'Resultados publicados'))
    t = [{'lab': 'Beneficio por acción', 'real': eps, 'fc': e.get('epsF') or '', 'prev': e.get('epsP') or '', 'color': res}]
    if e.get('revA'):
        c = comparar(e['revA'], e.get('revF'), True)
        t.append({'lab': 'Ventas', 'real': e['revA'], 'fc': e.get('revF') or '', 'prev': e.get('revP') or '', 'color': c})
    h, _ = hora_earn(e)
    cab = fecha_txt(e['d']) + {'Apertura': ' · antes de la apertura', 'Cierre': ' · tras el cierre'}.get(h, '')
    im = tarjeta_resultado(cab, 'RESULTADOS', '%s (%s)' % (e['co'], e.get('tk', '')), e.get('s') or 1, [], ver, t,
                           que_es=leer_explicaciones().get('corp', ''))
    txt = ['🏢 <b>%s (%s)</b> %s' % (esc(e['co']), esc(e.get('tk', '')), '⭐' * (e.get('s') or 1)),
           '%s %s' % (EMO[ver[0]], esc(ver[1]))]
    for r in t:
        txt.append('%s: %s%s' % (r['lab'], esc(bonito(r['real'])), (' (previsión ' + esc(bonito(r['fc'])) + ')') if r['fc'] else ''))
    return im, '\n'.join(txt)


MESES = 'enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre'


def base_dato(ev):
    """Nombre del dato sin el mes ni el trimestre («IPC de EE. UU., noviembre» → «IPC de EE. UU.»)."""
    t = re.sub(r',?\s*\(?(?:' + MESES + r')(?:\s+de\s+\d{4})?\)?\s*$', '', ev.strip(), flags=re.I)
    t = re.sub(r',?\s*\(?(?:[1-4]\.?º?\s*trimestre|T[1-4])(?:\s+de\s+\d{4})?\)?\s*$', '', t, flags=re.I)
    return re.sub(r'\s*\((?:avance|preliminar|final|revisión|segunda estimación|tercera estimación)\)', '', t, flags=re.I).strip()


def es_semanal(e):
    ev = e.get('ev', '')
    return e.get('k') in ('gas', 'crude') or bool(re.search(r'Peticiones|subsidio|semanal|Inventarios|Almacenamientos|MBA|Baker', ev, re.I))


def completar_anterior(cal, items):
    """Si un dato no trae «Anterior» en el Calendario, pone el valor real de la vez anterior del mismo dato
    (del propio Calendario o de actuales.json). La previsión no se inventa: si falta, falta."""
    reales = {}
    for i in items:
        if 'match' in i and i.get('act'):
            reales[(i['d'], base_dato(i['match']))] = i['act']
    for e in cal:
        if e.get('act'):
            reales[(e['d'], base_dato(e.get('ev', '')))] = e['act']
    for e in cal:
        if e.get('prev') or e.get('k') == 'hol' or not e.get('d'):
            continue
        d0 = dt.date.fromisoformat(e['d'])
        semanal = es_semanal(e)
        antes = []
        for (d, ev), v in reales.items():
            if ev != base_dato(e.get('ev', '')):
                continue
            dias = (d0 - dt.date.fromisoformat(d)).days
            # semanal: la semana pasada (5–9 días); mensual y demás: la publicación anterior (20–100 días)
            if (semanal and 5 <= dias <= 9) or (not semanal and 20 <= dias <= 100):
                antes.append((d, v))
        if antes:
            e['prev'] = sorted(antes)[-1][1]


def candidatos(cal, earn, items, hoy):
    """[(clave, tipo, evento, real, res, sube)] de lo importante con dato real de hoy o de ayer."""
    desde = (dt.date.fromisoformat(hoy) - dt.timedelta(days=2)).isoformat()
    completar_anterior(cal, items)
    out = []
    auto = {(i['d'], i['match']): i for i in items if 'match' in i}
    auto_e = {(i['d'], i['co']): i for i in items if 'co' in i}
    for e in cal:
        if not (desde <= e.get('d', '') <= hoy) or not importante(e) or e.get('k') == 'hol':
            continue
        a = auto.get((e['d'], e['ev']))
        act = e.get('act') or (a or {}).get('act')
        if not act:
            continue
        res = e.get('res') or (a or {}).get('res') or ''
        sube = {'alto': True, 'bajo': False}.get((a or {}).get('dir', ''))
        out.append(('%s|%s' % (e['d'], e['ev']), 'dato', e, act, res, sube))
    for e in earn:
        if not (desde <= e.get('d', '') <= hoy) or (e.get('s') or 1) < 2:
            continue
        a = auto_e.get((e['d'], e['co']))
        eps = e.get('epsA') or (a or {}).get('epsA')
        if not eps:
            continue
        out.append(('%s|%s' % (e['d'], e['co']), 'empresa', e, eps, e.get('res') or (a or {}).get('res') or '', None))
    return out


def resultados(hoy, prueba):
    est = leer_estado_res()
    cal, earn = leer_calendario()
    cands = candidatos(cal, earn, leer_actuales(), hoy)
    if est is None and not prueba:
        # primera vez: lo que ya había no se manda (solo lo que salga a partir de ahora)
        est = {'enviados': [c[0] for c in cands]}
        guardar_estado_res(est)
        print('Estado creado con %d resultados ya existentes (no se mandan).' % len(cands))
        return
    est = est or {'enviados': []}
    hechos = set(est['enviados'])
    n = 0
    for clave, tipo, e, real, res, sube in cands:
        if clave in hechos and not prueba:
            continue
        try:
            im, txt = tarjeta_dato(e, real, res, sube) if tipo == 'dato' else tarjeta_empresa(e, real, res)
            mid = enviar(im, txt, re.sub(r'[^\w-]+', '_', clave)[:80] + '.png', prueba)
            if mid:
                est.setdefault('ids', {})[clave] = mid      # número de mensaje, por si hay que borrarlo
        except Exception as ex:
            print('No he podido mandar %s: %s' % (clave, ex), file=sys.stderr)
            continue
        est['enviados'].append(clave)
        n += 1
    if not prueba and n:
        est['enviados'] = est['enviados'][-400:]
        est['ids'] = {k: v for k, v in est.get('ids', {}).items() if k in est['enviados']}
        guardar_estado_res(est)
    print('Resultados enviados:', n)


def corregir(lista, hoy):
    """Rehace avisos ya publicados con el formato actual: lista «clave=número;clave=número».
    Antes de tocar un mensaje comprueba que es ese aviso (su pie de texto antiguo tiene que coincidir: Telegram
    contesta «message is not modified»). Luego cambia la imagen por la tarjeta nueva y quita el texto."""
    est = leer_estado_res() or {'enviados': []}
    cal, earn = leer_calendario()
    cands = {c[0]: c for c in candidatos(cal, earn, leer_actuales(), hoy)}
    for par in [x for x in lista.split(';') if x.strip()]:
        clave, mid = par.rsplit('=', 1)
        clave, mid = clave.strip(), int(mid)
        if clave not in cands:
            print('No encuentro el aviso', clave); continue
        _, tipo, e, real, res, sube = cands[clave]
        im, txt = tarjeta_dato(e, real, res, sube) if tipo == 'dato' else tarjeta_empresa(e, real, res)
        if est.get('ids', {}).get(clave) == mid:
            pass        # lo mandó el bot ya sin texto y apuntó su número: es ese mensaje
        else:
          try:
            api('editMessageCaption', {'chat_id': CHAT, 'message_id': mid, 'caption': txt[:1024], 'parse_mode': 'HTML'})
            print('ATENCIÓN: el mensaje %d no tenía el texto de %s (lo he cambiado); paro.' % (mid, clave))
            break
          except Exception as ex:
            if 'not modified' not in str(ex):
                print('El mensaje %d no es el aviso %s (%s); no lo toco.' % (mid, clave, str(ex)[:120])); continue
        buf = io.BytesIO(); im.save(buf, 'PNG', optimize=True)
        b = uuid.uuid4().hex
        media = json.dumps({'type': 'photo', 'media': 'attach://foto'})
        cuerpo = b''.join([
            ('--%s\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n%s\r\n' % (b, CHAT)).encode(),
            ('--%s\r\nContent-Disposition: form-data; name="message_id"\r\n\r\n%d\r\n' % (b, mid)).encode(),
            ('--%s\r\nContent-Disposition: form-data; name="media"\r\n\r\n%s\r\n' % (b, media)).encode(),
            ('--%s\r\nContent-Disposition: form-data; name="foto"; filename="tarjeta.png"\r\nContent-Type: image/png\r\n\r\n' % b).encode()
            + buf.getvalue() + b'\r\n', ('--%s--\r\n' % b).encode()])
        req = urllib.request.Request('https://api.telegram.org/bot%s/editMessageMedia' % TOKEN, data=cuerpo,
                                     headers={'Content-Type': 'multipart/form-data; boundary=%s' % b})
        with urllib.request.urlopen(req, timeout=60) as r:
            j = json.load(r)
        print('Corregido %s (mensaje %d): %s' % (clave, mid, j.get('ok')))
        est.setdefault('ids', {})[clave] = mid
        if clave not in est['enviados']:
            est['enviados'].append(clave)
        time.sleep(1.2)
    guardar_estado_res(est)


def main():
    args = sys.argv[1:]
    modo = args[0] if args else ''
    prueba = args[args.index('--prueba') + 1] if '--prueba' in args else None
    hoy = args[args.index('--fecha') + 1] if '--fecha' in args else dt.datetime.now(TZ).date().isoformat()
    if prueba:
        os.makedirs(prueba, exist_ok=True)
    elif not TOKEN or not CHAT:
        print('Sin TELEGRAM_TOKEN o TELEGRAM_CHAT_ID: no envío nada.')
        return
    if modo == 'agenda':
        agenda(hoy, prueba, '--forzar' in args)
    elif modo == 'resultados':
        resultados(hoy, prueba)
    elif modo == 'corregir':
        corregir(args[1] if len(args) > 1 else '', hoy)
    else:
        print(__doc__)


if __name__ == '__main__':
    main()
