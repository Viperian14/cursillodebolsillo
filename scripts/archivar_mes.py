#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
archivar_mes.py — saca los análisis de un mes de index.html y los guarda en meses/AAAA-MM.js.

Uso (desde la raíz del repositorio):
    python3 scripts/archivar_mes.py 2026-10            # archiva octubre de 2026
    python3 scripts/archivar_mes.py 2026-10 --deshacer # lo devuelve a index.html

La web sigue siendo una sola página. En index.html cada análisis archivado se queda como una «ficha corta»
(activo, fecha, modo, título y "_mes"), así que sigue saliendo en el selector de fechas y en los enlaces
(#GC-2026-10-24). Al elegirlo, la página descarga meses/AAAA-MM.js una vez (con sus capturas dentro) y lo
muestra sin salir de cursillodebolsillo.com. scripts/generar_operativas.js también lee esos archivos, así que
operativas.json (el bot) no pierde nada.

Formato de meses/AAAA-MM.js:  CDB_MES("AAAA-MM", [ ...análisis completos... ]);
"""
import json, os, re, sys

STUB_KEYS = ("asset", "date", "mode", "title", "operativa")


def leer(index):
    s = open(index, encoding="utf-8").read()
    pre = "var ENTRIES = "
    i = s.index(pre) + len(pre)
    arr, end = json.JSONDecoder().raw_decode(s[i:])
    if json.dumps(arr, indent=2, ensure_ascii=False) != s[i:i + end]:
        sys.exit("El array ENTRIES no tiene el formato de json.dumps(indent=2): no toco nada.")
    return s, i, end, arr


def escribir(index, s, i, end, arr):
    out = s[:i] + json.dumps(arr, indent=2, ensure_ascii=False) + s[i + end:]
    open(index, "w", encoding="utf-8").write(out)
    return len(out.encode())


def main():
    if len(sys.argv) < 2 or not re.fullmatch(r"\d{4}-\d{2}", sys.argv[1]):
        sys.exit(__doc__)
    mes, deshacer = sys.argv[1], "--deshacer" in sys.argv
    index, ruta = "index.html", os.path.join("meses", mes + ".js")
    s, i, end, arr = leer(index)

    if deshacer:
        t = open(ruta, encoding="utf-8").read()
        full = json.loads(t[t.index("["):t.rindex("]") + 1])
        por = {(e["asset"], e["date"], e.get("mode")): e for e in full}
        nuevo = [por.get((e["asset"], e["date"], e.get("mode")), e) if e.get("_mes") == mes else e for e in arr]
        mb = escribir(index, s, i, end, nuevo)
        os.remove(ruta)
        print("Devuelto %s a index.html (%d análisis). index.html: %.1f MB" % (mes, len(full), mb / 1e6))
        return

    del_mes = [e for e in arr if e["date"].startswith(mes) and not e.get("_mes")]
    if not del_mes:
        sys.exit("No hay análisis de %s en index.html (o ya están archivados)." % mes)
    os.makedirs("meses", exist_ok=True)
    previos = []
    if os.path.exists(ruta):   # si ya había archivo de ese mes, se le añaden los nuevos
        t = open(ruta, encoding="utf-8").read()
        previos = json.loads(t[t.index("["):t.rindex("]") + 1])
    claves = {(e["asset"], e["date"], e.get("mode")) for e in del_mes}
    previos = [e for e in previos if (e["asset"], e["date"], e.get("mode")) not in claves]
    contenido = "CDB_MES(" + json.dumps(mes) + ", " + json.dumps(previos + del_mes, ensure_ascii=False) + ");\n"
    open(ruta, "w", encoding="utf-8").write(contenido)
    ids = {id(e) for e in del_mes}
    nuevo = []
    for e in arr:
        if id(e) in ids:
            st = {k: e[k] for k in STUB_KEYS if k in e}
            st["_mes"] = mes
            nuevo.append(st)
        else:
            nuevo.append(e)
    mb = escribir(index, s, i, end, nuevo)
    print("Archivado %s: %d análisis → %s (%.1f MB). index.html: %.1f MB" % (
        mes, len(del_mes), ruta, len(contenido.encode()) / 1e6, mb / 1e6))


if __name__ == "__main__":
    main()
