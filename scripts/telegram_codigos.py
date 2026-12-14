#!/usr/bin/env python3
"""Manda al grupo de Telegram de Cursillo de Bolsillo los códigos del indicador «Señales CdB · Zona».

Se ejecuta en el workflow «Operativas para el bot» después de generar operativas.json.
Genera el código de intradía (de hoy, hora de España) y el de swing (vigente hoy) con
scripts/codigo_tradingview.py y solo envía el que haya cambiado desde el último envío
(lo apunta en telegram_estado.json). El de swing queda fijado; el de intradía
no se fija y, al mandar uno nuevo, borra el anterior. Necesita los secretos TELEGRAM_TOKEN y TELEGRAM_CHAT_ID;
si faltan, no hace nada.
"""
import html, json, os, subprocess, sys, urllib.parse, urllib.error, urllib.request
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
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.load(r)
    except urllib.error.HTTPError as ex:      # Telegram explica el error en el cuerpo (p. ej. «message is not modified»)
        j = json.load(ex)
    if not j.get('ok'):
        raise RuntimeError(f'{metodo}: {j}')
    return j['result']


def periodo(cod):
    """«CDB|I|20261214|20261214|1145;…» → ('I', '20261214', '20261214'): tipo y fechas de vigencia del código."""
    p = (cod or '').split(';', 1)[0].split('|')
    return tuple(p[1:4]) if len(p) >= 4 else None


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
    # paso a la versión 2 (fija el swing, el intradía sin fijar y borra el anterior): quito el intradía fijado
    # por la versión 1 y vuelvo a mandar los dos para tener sus números de mensaje
    if estado.get('v') != 2:
        try:
            pm = api('getChat', {'chat_id': CHAT}).get('pinned_message') or {}
            if pm.get('from', {}).get('is_bot') and 'Código INTRADÍA' in pm.get('text', ''):
                api('deleteMessage', {'chat_id': CHAT, 'message_id': pm['message_id']})
        except Exception as e:
            print('No he podido quitar el intradía fijado antiguo:', e)
        estado = {'v': 2}
    sw, it = codigos(hoy)
    # fin de semana: el swing nuevo empieza el lunes; si hoy no hay ninguno vigente, mando el de los próximos días
    if not sw:
        from datetime import timedelta
        for k in (1, 2, 3):
            sw = codigos((ahora + timedelta(days=k)).strftime('%Y-%m-%d'))[0]
            if sw:
                break
    enviados, cambio = [], False
    for clave, cod, titulo in (('intradia', it, f'📈 Código INTRADÍA · {fecha}'),
                               ('swing', sw, '📊 Código SWING (semana)')):
        if not cod or estado.get(clave) == cod:
            continue
        texto = (f'<b>{titulo}</b>\nCópialo entero y pégalo en «Código {"INTRADÍA" if clave == "intradia" else "SWING"}» '
                 f'del indicador Señales CdB · Zona (sustituye al anterior).\n<pre>{html.escape(cod)}</pre>')
        viejo = estado.get(clave + '_id')
        # Mismo día (intradía) o misma semana (swing): el código ya se publicó una vez. Si cambia después (otro chat
        # retoca el análisis o el Calendario añade una ventana de datos), se edita ese mismo mensaje: nunca se publica
        # dos veces (lo pidió el usuario el 14/12).
        if viejo and periodo(cod) == periodo(estado.get(clave, '')):
            try:
                api('editMessageText', {'chat_id': CHAT, 'message_id': viejo, 'text': texto, 'parse_mode': 'HTML',
                                        'disable_web_page_preview': 'true'})
                estado[clave] = cod
                enviados.append(clave + ' (editado)')
                continue
            except Exception as e:
                if 'not modified' in str(e):
                    estado[clave] = cod
                    cambio = True
                    continue
                print(f'No he podido editar el {clave} (mensaje {viejo}): {e}. No publico otro.')
                continue
        msg = api('sendMessage', {'chat_id': CHAT, 'text': texto, 'parse_mode': 'HTML', 'disable_web_page_preview': 'true'})
        try:
            if clave == 'swing':
                # el swing queda fijado; el de la semana anterior se desfija (el mensaje se queda)
                api('pinChatMessage', {'chat_id': CHAT, 'message_id': msg['message_id'], 'disable_notification': 'true'})
                if viejo:
                    api('unpinChatMessage', {'chat_id': CHAT, 'message_id': viejo})
            elif viejo:
                # el intradía no se fija y el del día anterior se borra
                api('deleteMessage', {'chat_id': CHAT, 'message_id': viejo})
        except Exception as e:
            print(f'Aviso ({clave}):', e)
        estado[clave] = cod
        estado[clave + '_id'] = msg['message_id']
        enviados.append(clave)
    if enviados or cambio:
        estado['ultimo'] = ahora.strftime('%Y-%m-%d %H:%M')
        json.dump(estado, open(ESTADO, 'w'), ensure_ascii=False, indent=1)
    print('Enviados:', ', '.join(enviados) or 'ninguno (sin cambios)')


if __name__ == '__main__':
    main()
