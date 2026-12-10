#!/usr/bin/env python3
"""Manda al grupo de Telegram de Cursillo de Bolsillo los códigos del indicador «Señales CdB · Zona».

Se ejecuta en el workflow «Operativas para el bot» después de generar operativas.json.
Genera el código de intradía (de hoy, hora de España) y el de swing (vigente hoy) con
scripts/codigo_tradingview.py y solo envía el que haya cambiado desde el último envío
(lo apunta en telegram_estado.json). Necesita los secretos TELEGRAM_TOKEN y TELEGRAM_CHAT_ID;
si faltan, no hace nada.
"""
import html, json, os, subprocess, sys, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.environ.get('TELEGRAM_TOKEN', '').strip()
CHAT = os.environ.get('TELEGRAM_CHAT_ID', '').strip()
ESTADO = 'telegram_estado.json'
DIAS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']
MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']


def api(metodo, datos):
    req = urllib.request.Request(f'https://api.telegram.org/bot{TOKEN}/{metodo}',
                                 data=urllib.parse.urlencode(datos).encode())
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.load(r)
    if not j.get('ok'):
        raise RuntimeError(f'{metodo}: {j}')
    return j['result']


def codigos(hoy):
    out = subprocess.run([sys.executable, 'scripts/codigo_tradingview.py', 'operativas.json', hoy],
                         capture_output=True, text=True, check=True).stdout.strip()
    sw, it = [], []
    destino = None
    for linea in out.split('\n'):
        if linea.startswith('CDB|S'):
            destino = sw
        elif linea.startswith('CDB|I'):
            destino = it
        if destino is not None and linea.strip():
            destino.append(linea.strip())
    limpia = lambda ls: '\n'.join(ls).rstrip(';')
    return limpia(sw), limpia(it)


def main():
    if not TOKEN or not CHAT:
        print('Sin TELEGRAM_TOKEN o TELEGRAM_CHAT_ID: no envío nada.')
        return
    ahora = datetime.now(ZoneInfo('Europe/Madrid'))
    hoy = ahora.strftime('%Y-%m-%d')
    fecha = f'{DIAS[ahora.weekday()]} {ahora.day} de {MESES[ahora.month - 1]}'
    try:
        estado = json.load(open(ESTADO))
    except Exception:
        estado = {}
    sw, it = codigos(hoy)
    enviados = []
    for clave, cod, titulo, fijar in (('intradia', it, f'📈 Código INTRADÍA · {fecha}', True),
                                      ('swing', sw, '📊 Código SWING (semana)', False)):
        if not cod or estado.get(clave) == cod:
            continue
        texto = (f'<b>{titulo}</b>\nCópialo entero y pégalo en «Código {"INTRADÍA" if clave == "intradia" else "SWING"}» '
                 f'del indicador Señales CdB · Zona (sustituye al anterior).\n<pre>{html.escape(cod)}</pre>')
        msg = api('sendMessage', {'chat_id': CHAT, 'text': texto, 'parse_mode': 'HTML', 'disable_web_page_preview': 'true'})
        if fijar:
            try:
                api('pinChatMessage', {'chat_id': CHAT, 'message_id': msg['message_id'], 'disable_notification': 'true'})
            except Exception as e:
                print('No he podido fijar el mensaje:', e)
        estado[clave] = cod
        enviados.append(clave)
    if enviados:
        estado['ultimo'] = ahora.strftime('%Y-%m-%d %H:%M')
        json.dump(estado, open(ESTADO, 'w'), ensure_ascii=False, indent=1)
    print('Enviados:', ', '.join(enviados) or 'ninguno (sin cambios)')


if __name__ == '__main__':
    main()
