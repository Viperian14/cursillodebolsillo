#!/usr/bin/env python3
"""Acciones manuales del bot de Telegram (@BotCdBBot), lanzadas desde GitHub Actions.

  enviar: manda TEXTO (HTML de Telegram: <b>, <i>, <pre>, <a href>) al destino y, si FIJAR=true, lo fija.
  borrar: borra el mensaje MENSAJE del destino.
  fijar / desfijar: fija o desfija el mensaje MENSAJE.
Destino: «canal» (CdB NEWS, secreto TELEGRAM_CHAT_ID) «grupo» (CURSILLO DE BOLSILLO) o «senales» (Señales CdB).
Imprime la respuesta de Telegram (con el número de mensaje) para poder borrarlo o fijarlo después.
"""
import json, os, sys, urllib.parse, urllib.request

GRUPO = '-1005719551020'
SENALES = '-1005765676640'
TOKEN = os.environ['TELEGRAM_TOKEN'].strip()
DEST = os.environ.get('DESTINO', 'canal')
CHAT = GRUPO if DEST == 'grupo' else SENALES if DEST == 'senales' else os.environ['TELEGRAM_CHAT_ID'].strip()


def api(metodo, datos):
    req = urllib.request.Request(f'https://api.telegram.org/bot{TOKEN}/{metodo}', data=urllib.parse.urlencode(datos).encode())
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.load(r)
    except urllib.error.HTTPError as e:
        j = json.load(e)
    print(metodo, '→', json.dumps(j, ensure_ascii=False)[:600])
    if not j.get('ok'):
        sys.exit(1)
    return j['result']


acc = os.environ.get('ACCION', 'enviar')
if acc == 'enviar':
    m = api('sendMessage', {'chat_id': CHAT, 'text': os.environ['TEXTO'].replace('\\n', '\n'), 'parse_mode': 'HTML',
                            'disable_web_page_preview': 'true'})
    print('MENSAJE_ID', m['message_id'])
    if os.environ.get('FIJAR') == 'true':
        api('pinChatMessage', {'chat_id': CHAT, 'message_id': m['message_id'], 'disable_notification': 'true'})
elif acc in ('borrar', 'fijar', 'desfijar'):
    metodo = {'borrar': 'deleteMessage', 'fijar': 'pinChatMessage', 'desfijar': 'unpinChatMessage'}[acc]
    for mid in os.environ['MENSAJE'].replace(' ', '').split(','):
        api(metodo, {'chat_id': CHAT, 'message_id': mid})
else:
    sys.exit('Acción desconocida: ' + acc)
