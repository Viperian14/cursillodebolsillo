"""Prueba (no publica nada): cobertura del Calendario con el código actual."""
import sys, datetime as dt, re
sys.argv = ['x']
import telegram_calendario as tc, actualizar_actuales as aa, reloj
cal, _ = tc.leer_calendario()
hoy = dt.date(2026, 12, 17)
hasta = hoy + dt.timedelta(days=14)
hechos = {(i.get('d'), i.get('match')) for i in tc.leer_actuales() if i.get('act')}
RAP = {'primero', 'con_respaldo', 'calc_crudo', 'calc_gas', '<lambda>'}
def fuente(ev):
    h = aa.manejador(ev)
    if not h:
        return '— (a mano o sin cifra)'
    fn = h[1]
    nombre = getattr(fn, '__name__', '?')
    cl = getattr(fn, '__closure__', None) or ()
    internas = []
    for c in cl:
        try:
            v = c.cell_contents
        except ValueError:
            continue
        if isinstance(v, tuple):
            internas += [getattr(x, '__name__', '?') for x in v]
        elif callable(v):
            internas.append(getattr(v, '__name__', '?'))
    code = fn.__code__.co_names if hasattr(fn, '__code__') else ()
    return '%s %s %s' % (h[0], '[' + ' > '.join(internas) + ']' if internas else '', ' '.join(n for n in code if n not in ('m', 'y', 'd'))[:60])
print('=== Datos del %s al %s (★★ y ★★★, subastas, bancos centrales; s = estrellas) ===' % (hoy, hasta))
for e in sorted(cal, key=lambda e: (e.get('d', ''), e.get('h') or '')):
    if not (hoy.isoformat() <= e.get('d', '') <= hasta.isoformat()) or e.get('k') == 'hol':
        continue
    imp = tc.importante(e)
    if not imp and not aa.manejador(e.get('ev', '')):
        continue
    t = aa.hora_evento(e)
    est = 'YA' if (e['d'], e['ev']) in hechos else ''
    print('%s %5s s%s %-3s %-75s | %s' % (e['d'][5:], e.get('h') or '-', e.get('s', '?'), est, e['ev'][:75], fuente(e['ev'])))
print('\n=== Plan del reloj (lecturas) de hoy y mañana ===')
U = dt.timezone.utc
for t, wf, ent, mot in reloj.plan(dt.datetime(2026, 12, 17, 9, 0, tzinfo=U), dt.datetime(2026, 12, 18, 23, 0, tzinfo=U)):
    if 'tardía' in mot:
        continue
    print(t.astimezone(reloj.TZ).strftime('%a %d %H:%M'), wf, '·', mot[:110])
