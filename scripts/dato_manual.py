#!/usr/bin/env python3
"""Dato real escrito a mano (por Telegram) para los datos que no tienen fuente automática gratuita.

Lo lanza el workflow «Dato manual» (dato_manual.yml), que a su vez lanza el Reloj cuando el usuario autorizado
escribe al bot en privado «/dato <nombre> = <valor>». Guarda el valor en actuales.json como un dato real más
(la web lo pinta y el aviso de Telegram sale igual que los automáticos) y contesta al usuario.

Entradas (variables de entorno): FECHA (AAAA-MM-DD), EVENTO (nombre exacto del Calendario), VALOR, RES (up/down/''),
RESPONDER (chat del usuario, opcional), TELEGRAM_TOKEN.
"""
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import actualizar_actuales as aa      # noqa: E402


def responder(texto):
    chat, token = os.environ.get('RESPONDER', '').strip(), os.environ.get('TELEGRAM_TOKEN', '').strip()
    if not chat or not token:
        return
    datos = urllib.parse.urlencode({'chat_id': chat, 'text': texto}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request('https://api.telegram.org/bot%s/sendMessage' % token, data=datos), timeout=30)
    except Exception as ex:
        print('No he podido contestar por Telegram:', ex)


def main():
    fecha, evento = os.environ['FECHA'].strip(), os.environ['EVENTO'].strip()
    valor = os.environ['VALOR'].replace('\\n', '\n').strip()
    res = os.environ.get('RES', '').strip()
    if res not in ('up', 'down'):
        res = ''
    path, cur = aa.cargar_actuales()
    items = [i for i in cur.get('items', []) if not (i.get('d') == fecha and i.get('match') == evento)]
    items.append({'d': fecha, 'match': evento, 'act': valor, 'res': res, 'fuente': 'manual',
                  'cuando': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')})
    cur['items'] = items
    aa.guardar_actuales(path, cur)
    print('Guardado:', fecha, evento, '=', valor.replace('\n', ' · '), res)
    responder('Guardado: %s = %s. El aviso sale en el canal en un momento.' % (evento, valor.replace('\n', ' · ')))


if __name__ == '__main__':
    main()
