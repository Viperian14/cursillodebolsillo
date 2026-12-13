#!/usr/bin/env python3
"""Web con clave: cifra index.html y acciones.html para que solo se lean con usuario y clave.

En el repositorio (público) la web está SIEMPRE cifrada. Cada página se guarda como una portada de bienvenida
más el contenido cifrado en «sobres» (trozos). Un trozo que no cambia da siempre el mismo sobre, así que al
publicar un análisis nuevo solo cambian los sobres de ese análisis y el repositorio crece como antes.

Llaves:
  - Llave maestra (32 bytes, en base64): secreto de GitHub CDB_LLAVE y documento privado del proyecto.
    No cambia nunca. Se lee de la variable CDB_LLAVE, del archivo ~/.cdb_llave o de --llave ARCHIVO.
  - Llave del contenido: la que abre los sobres. Va guardada en accesos.json, cerrada con la maestra
    y con la clave de cada usuario. Cambia al dar de baja a alguien (nueva-llave).
  - Llave de NinjaTrader: sale de la maestra (comando «llave-nt»); cifra operativas_nt.json.

Uso:
  python3 scripts/web_clave.py abrir                 # descifra index.html y acciones.html para editarlos
  python3 scripts/web_clave.py cerrar                # vuelve a cifrarlos (obligatorio antes del commit)
  python3 scripts/web_clave.py leer index.html       # escribe la página descifrada en la salida (bots)
  python3 scripts/web_clave.py alta NOMBRE [--siempre]   # alta de un usuario; imprime su clave (una sola vez).
                                                     #   --siempre: no caduca nunca (cuenta de Ian). Clave elegida: variable CDB_CLAVE_NUEVA
  python3 scripts/web_clave.py baja NOMBRE           # quita el usuario de accesos.json
  python3 scripts/web_clave.py nueva-llave CLAVES.json   # cambia la llave del contenido; CLAVES.json = {usuario: clave}
  python3 scripts/web_clave.py nt operativas.json operativas_nt.json   # cifra las operativas para NinjaTrader
  python3 scripts/web_clave.py llave-nt              # imprime la llave que se pone en NinjaTrader
  python3 scripts/web_clave.py estado                # dice si las páginas están cifradas o abiertas
"""
import base64, gzip, hashlib, hmac, json, os, re, secrets, subprocess, sys, zlib
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import padding as sympad
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGINAS = ['index.html', 'acciones.html']
ACCESOS = os.path.join(ROOT, 'accesos.json')
PLANTILLA = os.path.join(ROOT, 'scripts', 'portada_clave.html')
MARCA = '<meta name="cdb-cifrada" content="2">'
ITER = 310000
MIN_TROZO, MAX_TROZO = 64 * 1024, 1024 * 1024


def b64(b): return base64.b64encode(b).decode()
def d64(s): return base64.b64decode(s)


def cifrada(texto): return MARCA in texto[:4000]


# ---------- llaves ----------
def llave_maestra(ruta=None):
    v = os.environ.get('CDB_LLAVE', '').strip()
    if not v and ruta: v = open(ruta).read().strip()
    if not v:
        p = os.path.expanduser('~/.cdb_llave')
        if os.path.exists(p): v = open(p).read().strip()
    if not v:
        sys.exit('Falta la llave maestra: variable CDB_LLAVE, archivo ~/.cdb_llave o --llave ARCHIVO.')
    k = d64(v)
    if len(k) != 32: sys.exit('La llave maestra no es válida (tienen que ser 32 bytes en base64).')
    return k


def derivar(clave, sal):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=sal, iterations=ITER).derive(clave.encode('utf-8'))


def cerrar_con(llave, dato):
    iv = os.urandom(12)
    return [b64(iv), b64(AESGCM(llave).encrypt(iv, dato, None))]


def leer_accesos():
    if not os.path.exists(ACCESOS): return {'llave': None, 'usuarios': {}}
    return json.load(open(ACCESOS, encoding='utf-8'))


def guardar_accesos(a):
    json.dump(a, open(ACCESOS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True)
    open(ACCESOS, 'a').write('\n')


def llave_contenido(km, crear=False):
    a = leer_accesos()
    if not a.get('llave'):
        if not crear: sys.exit('accesos.json no tiene llave del contenido: da de alta un usuario primero.')
        kc = AESGCM.generate_key(256)
        a['llave'] = cerrar_con(km, kc); guardar_accesos(a)
        return kc
    iv, ct = a['llave']
    return AESGCM(km).decrypt(d64(iv), d64(ct), None)


def llave_nt(km):
    return hmac.new(km, b'cdb-ninjatrader', hashlib.sha256).digest()


# ---------- sobres ----------
def trozos(texto):
    """Corta por líneas en puntos que dependen solo del contenido: un cambio solo mueve los trozos cercanos."""
    out, actual, tam = [], [], 0
    for linea in texto.splitlines(keepends=True):
        actual.append(linea); tam += len(linea)
        if tam >= MAX_TROZO or (tam >= MIN_TROZO and (zlib.crc32(linea.encode('utf-8')) & 31) == 0):
            out.append(''.join(actual)); actual, tam = [], 0
    if actual: out.append(''.join(actual))
    return out


def sobre(kc, trozo):
    datos = trozo.encode('utf-8')
    iv = hmac.new(kc, datos, hashlib.sha256).digest()[:12]   # mismo trozo -> mismo sobre
    return b64(iv + AESGCM(kc).encrypt(iv, gzip.compress(datos, 9, mtime=0), None))


def abrir_sobre(kc, linea):
    b = d64(linea)
    return gzip.decompress(AESGCM(kc).decrypt(b[:12], b[12:], None)).decode('utf-8')


def hero(textos):
    for t in textos:
        m = re.search(r'--hero:\s*url\((data:image/[^)]+)\)', t)
        if m: return m.group(1)
    sys.exit('No encuentro la imagen de la portada (--hero).')


def cifrar_pagina(texto, kc, usuarios, img):
    lineas = '\n'.join(sobre(kc, t) for t in trozos(texto))
    accesos = {u: v for u, v in usuarios.items()}
    siempre = sorted(leer_accesos().get('siempre', []))
    p = open(PLANTILLA, encoding='utf-8').read()
    return (p.replace('__MARCA__', MARCA).replace('__HERO__', img).replace('__ITER__', str(ITER))
             .replace('__ACCESOS__', json.dumps(accesos, separators=(',', ':'), sort_keys=True))
             .replace('__SIEMPRE__', json.dumps(siempre)).replace('__SOBRES__', lineas))


def descifrar_pagina(texto, kc):
    m = re.search(r'<script id="cdb-sobres" type="application/octet-stream">\s*(.*?)\s*</script>', texto, re.S)
    if not m: sys.exit('La página no tiene sobres.')
    return ''.join(abrir_sobre(kc, l) for l in m.group(1).split('\n') if l.strip())


_CACHE = {}


def leer(ruta, km=None):
    """Para los bots: devuelve la página sin cifrar (si ya lo está, tal cual). Guarda la última lectura."""
    st = os.stat(ruta); clave = (os.path.abspath(ruta), st.st_mtime_ns, st.st_size)
    if clave in _CACHE: return _CACHE[clave]
    t = open(ruta, encoding='utf-8').read()
    if cifrada(t):
        km = km or llave_maestra()
        t = descifrar_pagina(t, llave_contenido(km))
    _CACHE.clear(); _CACHE[clave] = t
    return t


# ---------- protección: no subir nunca la web abierta ----------
GANCHO = """#!/bin/sh
# Instalado por scripts/web_clave.py: no deja hacer commit de la web sin cifrar.
for f in index.html acciones.html; do
  if git diff --cached --name-only | grep -qx "$f"; then
    if ! git show ":$f" 2>/dev/null | head -c 4000 | grep -q 'name="cdb-cifrada"'; then
      echo "ALTO: $f está sin cifrar. Ejecuta: python3 scripts/web_clave.py cerrar" >&2
      exit 1
    fi
  fi
done
"""


def instalar_gancho():
    try:
        d = subprocess.run(['git', 'rev-parse', '--git-path', 'hooks'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        if not d: return
        d = os.path.join(ROOT, d) if not os.path.isabs(d) else d
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, 'pre-commit')
        open(p, 'w').write(GANCHO); os.chmod(p, 0o755)
    except Exception:
        pass


# ---------- NinjaTrader (AES-256-CBC + HMAC-SHA256: lo lee .NET Framework 4.8) ----------
def cifrar_nt(km, datos):
    k = llave_nt(km)
    ke = hmac.new(k, b'cifrar', hashlib.sha256).digest(); kmac = hmac.new(k, b'firmar', hashlib.sha256).digest()
    iv = hmac.new(ke, datos, hashlib.sha256).digest()[:16]   # mismo contenido -> mismo archivo (sin commits vacíos)
    pad = sympad.PKCS7(128).padder(); d = pad.update(datos) + pad.finalize()
    enc = Cipher(algorithms.AES(ke), modes.CBC(iv)).encryptor(); ct = enc.update(d) + enc.finalize()
    mac = hmac.new(kmac, iv + ct, hashlib.sha256).digest()
    return {'v': 1, 'nota': 'Operativas cifradas para NinjaTrader (AES-256-CBC + HMAC-SHA256).', 'iv': b64(iv), 'datos': b64(ct), 'mac': b64(mac)}


def descifrar_nt(clave_nt, obj):
    k = d64(clave_nt)
    ke = hmac.new(k, b'cifrar', hashlib.sha256).digest(); kmac = hmac.new(k, b'firmar', hashlib.sha256).digest()
    iv, ct = d64(obj['iv']), d64(obj['datos'])
    if not hmac.compare_digest(hmac.new(kmac, iv + ct, hashlib.sha256).digest(), d64(obj['mac'])): raise ValueError('firma mala')
    dec = Cipher(algorithms.AES(ke), modes.CBC(iv)).decryptor(); d = dec.update(ct) + dec.finalize()
    u = sympad.PKCS7(128).unpadder(); return u.update(d) + u.finalize()


# ---------- órdenes ----------
def cmd_abrir(km):
    kc = llave_contenido(km)
    for f in PAGINAS:
        p = os.path.join(ROOT, f); t = open(p, encoding='utf-8').read()
        if cifrada(t):
            open(p, 'w', encoding='utf-8').write(descifrar_pagina(t, kc)); print('Abierta:', f)
        else:
            print('Ya estaba abierta:', f)
    instalar_gancho()
    print('Recuerda: python3 scripts/web_clave.py cerrar antes del commit.')


def cmd_cerrar(km):
    a = leer_accesos()
    if not a.get('usuarios'):
        print('La web todavía no tiene usuarios (accesos.json): no se cifra.'); return
    kc = llave_contenido(km)
    textos = {f: open(os.path.join(ROOT, f), encoding='utf-8').read() for f in PAGINAS}
    img = hero(list(textos.values()))
    for f, t in textos.items():
        if cifrada(t): print('Ya estaba cifrada:', f); continue
        out = cifrar_pagina(t, kc, a['usuarios'], img)
        assert descifrar_pagina(out, kc) == t, 'la comprobación del cifrado ha fallado'
        open(os.path.join(ROOT, f), 'w', encoding='utf-8').write(out)
        print('Cifrada: %s (%.1f MB)' % (f, len(out) / 1e6))
    instalar_gancho()


def recifrar_todo(km, kc_vieja, kc_nueva, usuarios):
    """Vuelve a cifrar las páginas (por ejemplo, con la llave nueva o con la lista de usuarios cambiada)."""
    textos = {}
    for f in PAGINAS:   # las páginas abiertas se quedan abiertas: se cifran con la llave nueva al «cerrar»
        t = open(os.path.join(ROOT, f), encoding='utf-8').read()
        if cifrada(t): textos[f] = descifrar_pagina(t, kc_vieja)
    if not textos: return
    img = hero(list(textos.values()))
    for f, t in textos.items():
        open(os.path.join(ROOT, f), 'w', encoding='utf-8').write(cifrar_pagina(t, kc_nueva, usuarios, img))


def cmd_alta(km, nombre, siempre=False):
    u = nombre.strip().lower()
    if not re.fullmatch(r'[a-z0-9áéíóúñü._-]{2,30}', u): sys.exit('Nombre de usuario no válido (letras, números, punto o guion).')
    a = leer_accesos(); kc = llave_contenido(km, crear=True); a = leer_accesos()
    abc = 'abcdefghjkmnpqrstuvwxyz23456789'
    clave = os.environ.get('CDB_CLAVE_NUEVA') or '-'.join(''.join(secrets.choice(abc) for _ in range(4)) for _ in range(3))
    sal = os.urandom(16)
    a['usuarios'][u] = [b64(sal)] + cerrar_con(derivar(clave, sal), kc)
    if siempre: a['siempre'] = sorted(set(a.get('siempre', [])) | {u})
    guardar_accesos(a)
    recifrar_todo(km, kc, kc, a['usuarios'])
    print('Alta: %s\nClave: %s\n(Apúntala ahora: no se puede recuperar.)' % (u, clave))


def cmd_baja(km, nombre):
    u = nombre.strip().lower(); a = leer_accesos()
    if u not in a['usuarios']: sys.exit('No existe el usuario %s' % u)
    del a['usuarios'][u]; a['siempre'] = [x for x in a.get('siempre', []) if x != u]; guardar_accesos(a)
    kc = llave_contenido(km); recifrar_todo(km, kc, kc, a['usuarios'])
    print('Baja: %s. Para que su aparato deje de abrir la web, cambia la llave: nueva-llave CLAVES.json' % u)


def cmd_nueva_llave(km, ruta_claves):
    claves = {k.strip().lower(): v for k, v in json.load(open(ruta_claves, encoding='utf-8')).items()}
    a = leer_accesos(); kc_vieja = llave_contenido(km); kc = AESGCM.generate_key(256)
    falta = [u for u in a['usuarios'] if u not in claves]
    if falta: sys.exit('Faltan las claves de: ' + ', '.join(falta))
    usuarios = {}
    for u in a['usuarios']:
        sal = os.urandom(16); usuarios[u] = [b64(sal)] + cerrar_con(derivar(claves[u], sal), kc)
    a['usuarios'] = usuarios; a['llave'] = cerrar_con(km, kc)
    recifrar_todo(km, kc_vieja, kc, usuarios)
    guardar_accesos(a)
    print('Llave del contenido cambiada. Todos tendrán que volver a entrar con su clave.')


def main():
    args = sys.argv[1:]
    ruta = None
    if '--llave' in args:
        i = args.index('--llave'); ruta = args[i + 1]; del args[i:i + 2]
    if not args: print(__doc__); return
    c = args[0]
    if c == 'estado':
        for f in PAGINAS:
            t = open(os.path.join(ROOT, f), encoding='utf-8').read()
            print(f, 'cifrada' if cifrada(t) else 'ABIERTA (sin cifrar)')
        return
    km = llave_maestra(ruta)
    if c == 'abrir': cmd_abrir(km)
    elif c == 'cerrar': cmd_cerrar(km)
    elif c == 'leer': sys.stdout.write(leer(args[1], km))
    elif c == 'alta': cmd_alta(km, args[1], '--siempre' in args)
    elif c == 'baja': cmd_baja(km, args[1])
    elif c == 'nueva-llave': cmd_nueva_llave(km, args[1])
    elif c == 'nt':
        json.dump(cifrar_nt(km, open(args[1], 'rb').read()), open(args[2], 'w'), indent=1); print('Cifrado para NinjaTrader:', args[2])
    elif c == 'llave-nt': print(b64(llave_nt(km)))
    else: sys.exit('Orden desconocida: ' + c)


if __name__ == '__main__':
    main()
