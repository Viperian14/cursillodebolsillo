#!/usr/bin/env python3
"""Cifra la web: genera una portada de bienvenida con usuario y clave que, al entrar,
descifra la web completa en el propio navegador.

Uso:
  python3 scripts/cifrar_web.py ENTRADA.html SALIDA.html --usuarios usuarios.json --llave llave.bin

- ENTRADA.html: la web completa sin cifrar (no se sube a ningún sitio público).
- usuarios.json: {"usuario": "clave", ...}  (privado; nunca en el repositorio).
- llave.bin: llave del contenido (32 bytes). Si no existe, se crea. Para quitar el acceso
  a alguien: se le borra de usuarios.json y se usa --llave-nueva (la llave cambia y su
  aparato deja de poder abrir lo que se publique después).
"""
import argparse, base64, gzip, json, os, re, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ITER = 310000


def b64(b):
    return base64.b64encode(b).decode()


def derivar(clave, sal):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=sal, iterations=ITER).derive(clave.encode('utf-8'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('entrada'); ap.add_argument('salida')
    ap.add_argument('--usuarios', required=True)
    ap.add_argument('--llave', required=True)
    ap.add_argument('--llave-nueva', action='store_true')
    a = ap.parse_args()

    html = open(a.entrada, encoding='utf-8').read()
    usuarios = json.load(open(a.usuarios, encoding='utf-8'))
    if not usuarios:
        sys.exit('usuarios.json está vacío')

    if a.llave_nueva or not os.path.exists(a.llave):
        open(a.llave, 'wb').write(AESGCM.generate_key(256))
    llave = open(a.llave, 'rb').read()

    # Contenido: gzip + AES-GCM
    iv = os.urandom(12)
    cif = AESGCM(llave).encrypt(iv, gzip.compress(html.encode('utf-8'), 9), None)

    # Llave envuelta con la clave de cada usuario
    acc = {}
    for u, c in usuarios.items():
        sal, iv2 = os.urandom(16), os.urandom(12)
        acc[u.strip().lower()] = [b64(sal), b64(iv2), b64(AESGCM(derivar(c, sal)).encrypt(iv2, llave, None))]

    m = re.search(r'--hero:\s*url\((data:image/[^)]+)\)', html)
    if not m:
        sys.exit('No encuentro la imagen de la portada (--hero)')
    hero = m.group(1)

    plantilla = open(os.path.join(os.path.dirname(__file__), 'portada_clave.html'), encoding='utf-8').read()
    out = (plantilla.replace('__HERO__', hero)
           .replace('__ITER__', str(ITER))
           .replace('__ACCESOS__', json.dumps(acc, separators=(',', ':')))
           .replace('__IV__', b64(iv))
           .replace('__CONTENIDO__', b64(cif)))
    open(a.salida, 'w', encoding='utf-8').write(out)
    print('Web cifrada: %s (%.1f MB; original %.1f MB; %d usuarios)' % (
        a.salida, len(out) / 1e6, len(html) / 1e6, len(acc)))


if __name__ == '__main__':
    main()
