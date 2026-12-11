#!/usr/bin/env python3
"""Reloj de los bots (workflow «Reloj»). Sustituye a los horarios de GitHub, que se saltan casi todas las ejecuciones.

Se queda en marcha dentro de GitHub Actions y, a su hora (de España, de lunes a viernes):
  - lanza «Datos reales del calendario» en modo franja (ventana=true) 1, 5 y 15 minutos después de cada HORA con
    datos del Calendario (los que salen a la misma hora se leen juntos en una sola lectura). Cuentan los datos que
    el bot de datos sabe rellenar y los que tienen aviso en Telegram;
  - lanza «Telegram · agenda del día» a las 08:58 (el script la manda a las 09:00 en punto);
  - lanza dos barridos de «Datos reales del calendario» (08:05 y 22:05).
Cada minuto vuelve a leer el Calendario de main, así que los cambios del Calendario se notan al momento.
Un trabajo de GitHub dura como mucho 6 horas: antes de llegar, lanza su relevo y termina.

  python3 scripts/reloj.py            # en marcha (en GitHub Actions)
  python3 scripts/reloj.py --plan     # solo enseña los lanzamientos de hoy y mañana
"""
import datetime as dt
import os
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
AGENDA = (8, 58)
BARRIDOS = ((8, 5), (22, 5))
DURACION = dt.timedelta(hours=5, minutes=40)   # luego lanza el relevo (GitHub corta a las 6 h)
MARGEN = dt.timedelta(minutes=3)               # un lanzamiento vale si llega hasta 3 min tarde


def plan(desde, hasta):
    """Lanzamientos entre dos instantes UTC: [(instante, workflow, entradas, motivo)]."""
    cal, _ = tc.leer_calendario()
    horas = {}
    for e in cal:
        if e.get('k') == 'hol' or not e.get('d'):
            continue
        if not (tc.importante(e) or aa.manejador(e.get('ev', ''))):
            continue
        t = aa.hora_evento(e)
        if t is None or t.astimezone(TZ).weekday() >= 5:
            continue
        horas.setdefault(t, []).append(e['ev'])
    out = []
    for t, evs in horas.items():
        for m in LECTURAS_MIN:
            out.append((t + dt.timedelta(minutes=m), 'actuales.yml', {'ventana': 'true'},
                        'lectura +%d min de las %s (%s)' % (m, t.astimezone(TZ).strftime('%H:%M'), '; '.join(evs)[:120])))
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


def actualizar_calendario():
    """Trae el index.html de main (el Calendario puede cambiar mientras el reloj está en marcha)."""
    subprocess.run(['git', 'fetch', '-q', '--depth', '1', 'origin', 'main'], cwd=ROOT, capture_output=True)
    subprocess.run(['git', 'checkout', '-q', 'FETCH_HEAD', '--', 'index.html'], cwd=ROOT, capture_output=True)


def main():
    ahora = dt.datetime.now(UTC)
    if '--plan' in sys.argv:
        for t, wf, ent, mot in plan(ahora - dt.timedelta(hours=1), ahora + dt.timedelta(days=2)):
            print(t.astimezone(TZ).strftime('%a %d/%m %H:%M'), wf, ent or '', '·', mot)
        return
    inicio = ahora
    hechos = set()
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
            pendientes = plan(ahora - MARGEN, ahora + dt.timedelta(minutes=2))
        except Exception as ex:      # un Calendario a medio escribir no debe parar el reloj
            print('No he podido leer el Calendario:', ex, flush=True)
            pendientes = []
        for t, wf, ent, mot in pendientes:
            clave = (t.isoformat(), wf, tuple(sorted(ent.items())))
            if t <= ahora and clave not in hechos:
                hechos.add(clave)
                lanzar(wf, ent, mot)
        # duerme hasta el próximo lanzamiento o 30 s
        siguiente = [t for t, *_ in pendientes if t > ahora]
        espera = min([30.0, (inicio + DURACION - ahora).total_seconds()] + [(t - ahora).total_seconds() for t in siguiente])
        time.sleep(max(1.0, espera))


if __name__ == '__main__':
    main()
