#!/usr/bin/env python3
"""Reloj de los bots (workflow «Reloj»). Sustituye a los horarios de GitHub, que se saltan casi todas las ejecuciones.

Se queda en marcha dentro de GitHub Actions y, a su hora (de España, de lunes a viernes):
  - lanza «Datos reales del calendario» en modo franja (ventana=true) 1, 5 y 15 minutos después de cada HORA con
    (en los de la EIA, también a los 30, 45, 60, 90, 120 y 180 min)
    datos del Calendario (los que salen a la misma hora se leen juntos en una sola lectura). Cuentan los datos que
    el bot de datos sabe rellenar y los que tienen aviso en Telegram;
  - lanza «Telegram · agenda del día» a las 08:58 (el script la manda a las 09:00 en punto);
  - lanza dos barridos de «Datos reales del calendario» (08:05 y 22:05);
  - Baker Hughes (viernes): lecturas cada 15 min de 19:00 a 20:30 y el sábado a las 00:00, 01:30, 02:30, 03:30 y 17:30.
Cada minuto vuelve a leer el Calendario de main, así que los cambios del Calendario se notan al momento.

Datos a mano por Telegram (para los que no tienen fuente gratuita): el administrador escribe al bot en privado
  /dato <nombre> = <valor>        p. ej. «/dato ISM manufacturero = 48,2 mejor» (mejor/peor al final es opcional)
  /pendientes                     lista los datos importantes de hoy que aún no tienen valor
y el Reloj lanza el workflow «Dato manual», que lo guarda en actuales.json y manda el aviso al canal.
Solo se aceptan mensajes de los números de Telegram de ADMINS; a cualquier otro el bot le contesta su número.
Un trabajo de GitHub dura como mucho 6 horas: antes de llegar, lanza su relevo y termina.

  python3 scripts/reloj.py            # en marcha (en GitHub Actions)
  python3 scripts/reloj.py --plan     # solo enseña los lanzamientos de hoy y mañana
"""
import datetime as dt
import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import telegram_calendario as tc          # noqa: E402  (importante() y el lector del Calendario)
import actualizar_actuales as aa          # noqa: E402  (manejador(): datos que el bot sabe rellenar)

TZ = ZoneInfo('Europe/Madrid')
UTC = dt.timezone.utc
REPO = 'Viperian14/cursillodebolsillo'
LECTURAS_MIN = (1, 5, 15)
# EIA (crudo y gas): si a los 15 min aún no está, se sigue leyendo hasta 3 horas después.
LECTURAS_EIA = (1, 5, 15, 30, 45, 60, 90, 120, 180)
# Algunas fuentes gratuitas tardan en tener la cifra (la API de la EIA, FRED, la ABS…): el 16/12 el crudo de las 16:30
# no estaba en la API a las 16:45 y no hubo más lecturas hasta el barrido de las 22:05. Por eso, mientras algún dato
# de esa hora siga sin valor real, el reloj sigue leyendo; en cuanto entra, deja de lanzar estas lecturas.
LECTURAS_TARDE_MIN = (25, 35, 45, 60, 75, 90, 120, 150, 180, 240, 300)
# Baker Hughes (viernes): lecturas cada 15 min de 19:00 a 20:30 (lo pidió el usuario) y la madrugada y la tarde del
# sábado, que es cuando OilPriceAPI suele tenerlo (historial: entre la 01:00 y las 02:20 de España; a veces por la tarde).
BAKER_VIERNES = [(19, 0), (19, 15), (19, 30), (19, 45), (20, 0), (20, 15), (20, 30)]
BAKER_SABADO = [(0, 0), (1, 30), (2, 30), (3, 30), (17, 30)]
AGENDA = (8, 58)
BARRIDOS = ((8, 5), (22, 5))
TG_TOKEN = os.environ.get('TELEGRAM_TOKEN', '').strip()
ADMINS = set()        # números de Telegram (user id) autorizados a mandar datos; los pone Claude cuando el usuario se los da
DURACION = dt.timedelta(hours=5, minutes=40)   # luego lanza el relevo (GitHub corta a las 6 h)
MARGEN = dt.timedelta(minutes=3)               # un lanzamiento vale si llega hasta 3 min tarde


def plan(desde, hasta):
    """Lanzamientos entre dos instantes UTC: [(instante, workflow, entradas, motivo)]."""
    cal, _ = tc.leer_calendario()
    hechos = {(i.get('d'), i.get('match')) for i in tc.leer_actuales() if i.get('act')}
    horas, baker, pendiente = {}, [], {}
    for e in cal:
        if e.get('k') == 'hol' or not e.get('d'):
            continue
        if not (tc.importante(e) or aa.manejador(e.get('ev', ''))):
            continue
        t = aa.hora_evento(e)
        if t is None or t.astimezone(TZ).weekday() >= 5:
            continue
        horas.setdefault(t, []).append(e['ev'])
        if aa.manejador(e.get('ev', '')) and not e.get('act') and (e['d'], e['ev']) not in hechos:
            pendiente.setdefault(t, []).append(e['ev'])
        if 'Baker Hughes' in e.get('ev', ''):
            baker.append(e)
    out = []
    for e in baker:
        v = dt.date.fromisoformat(e['d'])
        sab = v + dt.timedelta(days=1)
        for dia, horas_b, cuando in ((v, BAKER_VIERNES, 'viernes'), (sab, BAKER_SABADO, 'sábado')):
            for h, m in horas_b:
                out.append((dt.datetime(dia.year, dia.month, dia.day, h, m, tzinfo=TZ).astimezone(UTC), 'actuales.yml',
                            {'ventana': 'true'}, 'Baker Hughes, lectura del %s %02d:%02d' % (cuando, h, m)))
    for t, evs in horas.items():
        for m in (LECTURAS_EIA if any('de la EIA' in x for x in evs) else LECTURAS_MIN):
            out.append((t + dt.timedelta(minutes=m), 'actuales.yml', {'ventana': 'true'},
                        'lectura +%d min de las %s (%s)' % (m, t.astimezone(TZ).strftime('%H:%M'), '; '.join(evs)[:120])))
        if t in pendiente:
            for m in LECTURAS_TARDE_MIN:
                out.append((t + dt.timedelta(minutes=m), 'actuales.yml', {'ventana': 'true'},
                            'lectura tardía +%d min de las %s (sin valor aún: %s)' % (m, t.astimezone(TZ).strftime('%H:%M'), '; '.join(pendiente[t])[:120])))
    dia = desde.astimezone(TZ).date() - dt.timedelta(days=1)
    while dia <= hasta.astimezone(TZ).date():
        if dia.weekday() < 5:
            h, m = AGENDA
            out.append((dt.datetime(dia.year, dia.month, dia.day, h, m, tzinfo=TZ).astimezone(UTC), 'telegram_agenda.yml', {}, 'agenda'))
            for h, m in BARRIDOS:
                out.append((dt.datetime(dia.year, dia.month, dia.day, h, m, tzinfo=TZ).astimezone(UTC), 'actuales.yml', {}, 'barrido'))
        dia += dt.timedelta(days=1)
    # una sola lectura por minuto y workflow
    vistos, final = set(), []
    for x in sorted(out, key=lambda x: x[0]):
        clave = (x[0].replace(second=0, microsecond=0), x[1], tuple(sorted(x[2].items())))
        if clave not in vistos and desde <= x[0] <= hasta:
            vistos.add(clave)
            final.append(x)
    return final


def lanzar(workflow, entradas, motivo):
    cmd = ['gh', 'workflow', 'run', workflow, '-R', REPO, '--ref', 'main']
    for k, v in entradas.items():
        cmd += ['-f', '%s=%s' % (k, v)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    hora = dt.datetime.now(TZ).strftime('%H:%M:%S')
    print('%s  %s %s → %s %s' % (hora, workflow, entradas or '', 'OK' if r.returncode == 0 else 'ERROR',
                                 (r.stderr or '').strip()[:200]), '·', motivo, flush=True)


# ---------- datos a mano por Telegram ----------
def tg(metodo, datos):
    req = urllib.request.Request('https://api.telegram.org/bot%s/%s' % (TG_TOKEN, metodo), data=urllib.parse.urlencode(datos).encode())
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.load(r)
    except Exception as ex:
        print('Telegram %s: %s' % (metodo, ex), flush=True)
        return {}


def normal(t):
    t = unicodedata.normalize('NFD', t.lower())
    return ''.join(c for c in t if unicodedata.category(c) != 'Mn')


def pendientes(hoy):
    """Datos importantes de hoy y de los dos días anteriores que aún no tienen valor real."""
    cal, _ = tc.leer_calendario()
    hechos = {(i.get('d'), i.get('match')) for i in tc.leer_actuales() if i.get('act')}
    desde = (hoy - dt.timedelta(days=2)).isoformat()
    return [e for e in cal if desde <= e.get('d', '') <= hoy.isoformat() and e.get('k') != 'hol' and tc.importante(e)
            and not e.get('act') and (e['d'], e['ev']) not in hechos]


def buscar_evento(texto, hoy):
    palabras = [w for w in re.findall(r'\w+', normal(texto)) if len(w) >= 3]
    mejor, empate = [], 0
    for e in pendientes(hoy):
        n = sum(1 for w in palabras if w in normal(e['ev']))
        if n and (not mejor or n > empate):
            mejor, empate = [e], n
        elif n and n == empate:
            mejor.append(e)
    # a igualdad, el de hoy y el más reciente
    mejor.sort(key=lambda e: (e['d'], e.get('h') or ''), reverse=True)
    return mejor


def revisar_telegram(estado):
    if not TG_TOKEN:
        return
    j = tg('getUpdates', {'offset': estado.get('offset', 0), 'timeout': 0, 'allowed_updates': '["message"]'})
    for u in j.get('result', []):
        estado['offset'] = u['update_id'] + 1
        m = u.get('message') or {}
        if (m.get('chat') or {}).get('type') != 'private':
            continue
        uid, chat, texto = (m.get('from') or {}).get('id'), m['chat']['id'], (m.get('text') or '').strip()
        if uid not in ADMINS:
            tg('sendMessage', {'chat_id': chat, 'text': 'Hola. Tu número de Telegram es %s. Este bot solo acepta datos del administrador de CdB NEWS.' % uid})
            continue
        hoy = dt.datetime.now(TZ).date()
        if texto.startswith('/dato'):
            cuerpo = texto[5:].strip()
            if '=' not in cuerpo:
                tg('sendMessage', {'chat_id': chat, 'text': 'Escríbelo así: /dato ISM manufacturero = 48,2 (y «mejor» o «peor» al final si quieres).'})
                continue
            nombre, valor = [x.strip() for x in cuerpo.split('=', 1)]
            res = ''
            m2 = re.search(r'\s+(mejor|peor)\s*$', valor, re.I)
            if m2:
                res = 'up' if m2.group(1).lower() == 'mejor' else 'down'
                valor = valor[:m2.start()].strip()
            cand = buscar_evento(nombre, hoy)
            if not cand or not valor:
                tg('sendMessage', {'chat_id': chat, 'text': 'No encuentro «%s» entre los datos pendientes. Mira /pendientes.' % nombre})
                continue
            if len(cand) > 1 and cand[0]['d'] == cand[1]['d']:
                tg('sendMessage', {'chat_id': chat, 'text': 'Hay varios que encajan; sé más concreto:\n' + '\n'.join('· ' + e['ev'] for e in cand[:6])})
                continue
            e = cand[0]
            lanzar('dato_manual.yml', {'fecha': e['d'], 'evento': e['ev'], 'valor': valor.replace('\n', '\\n'), 'res': res,
                                       'responder': str(chat)}, 'dato manual: %s' % e['ev'])
            tg('sendMessage', {'chat_id': chat, 'text': 'Recibido: %s (%s) = %s. Lo guardo y sale el aviso en un minuto.' % (e['ev'], e['d'], valor)})
        elif texto.startswith('/pendientes') or texto.startswith('/start') or texto.startswith('/ayuda'):
            p = pendientes(hoy)
            lista = '\n'.join('· %s %s — %s' % (e['d'][8:10] + '/' + e['d'][5:7], e.get('h') or '', e['ev']) for e in p[-25:]) or '(ninguno)'
            tg('sendMessage', {'chat_id': chat, 'text': 'Datos importantes sin valor todavía:\n%s\n\nPara publicar uno: /dato <nombre> = <valor> [mejor|peor]' % lista})


def actualizar_calendario():
    """Trae el index.html de main (el Calendario puede cambiar mientras el reloj está en marcha)."""
    subprocess.run(['git', 'fetch', '-q', '--depth', '1', 'origin', 'main'], cwd=ROOT, capture_output=True)
    subprocess.run(['git', 'checkout', '-q', 'FETCH_HEAD', '--', 'index.html', 'actuales.json'], cwd=ROOT, capture_output=True)


def main():
    ahora = dt.datetime.now(UTC)
    if '--plan' in sys.argv:
        for t, wf, ent, mot in plan(ahora - dt.timedelta(hours=1), ahora + dt.timedelta(days=2)):
            print(t.astimezone(TZ).strftime('%a %d/%m %H:%M'), wf, ent or '', '·', mot)
        return
    inicio = ahora
    hechos = set()
    estado_tg = {}
    print('Reloj en marcha desde', inicio.astimezone(TZ).strftime('%d/%m %H:%M'), 'hora de España', flush=True)
    ultima_lectura = None
    while True:
        ahora = dt.datetime.now(UTC)
        if ahora - inicio >= DURACION:
            lanzar('reloj.yml', {}, 'relevo del reloj')
            return
        if ultima_lectura is None or ahora - ultima_lectura >= dt.timedelta(minutes=1):
            actualizar_calendario()
            ultima_lectura = ahora
        try:
            revisar_telegram(estado_tg)
        except Exception as ex:
            print('Telegram:', ex, flush=True)
        try:
            lista = plan(ahora - MARGEN, ahora + dt.timedelta(minutes=2))
        except Exception as ex:      # un Calendario a medio escribir no debe parar el reloj
            print('No he podido leer el Calendario:', ex, flush=True)
            lista = []
        for t, wf, ent, mot in lista:
            clave = (t.isoformat(), wf, tuple(sorted(ent.items())))
            if t <= ahora and clave not in hechos:
                hechos.add(clave)
                lanzar(wf, ent, mot)
        # duerme hasta el próximo lanzamiento o 30 s
        siguiente = [t for t, *_ in lista if t > ahora]
        espera = min([30.0, (inicio + DURACION - ahora).total_seconds()] + [(t - ahora).total_seconds() for t in siguiente])
        time.sleep(max(1.0, espera))


if __name__ == '__main__':
    main()
