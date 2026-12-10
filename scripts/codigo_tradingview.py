#!/usr/bin/env python3
import json, re, sys

def num(v):
    s = f"{v:.6f}".rstrip('0').rstrip('.')
    return s

def favor_h1(txt):
    # 1 si la operativa va a favor del H1 y no contra el H4 (sale de la frase «Va a favor de… / Va contra…»)
    fav = (re.search(r'a favor de ([^;.]*)', txt or '') or [None, ''])[1]
    con = (re.search(r'contra ([^;.]*)', txt or '') or [None, ''])[1]
    return '1' if 'H1' in fav and 'H4' not in con else '0'

def marcos(txt):
    # marcos de la frase «Va a favor de …» (antes de «contra»): H4.M15 · '-' si no va a favor de ninguno
    t = txt or ''
    fav = (re.search(r'a favor de\s+(.*?)(?:contra|$)', t) or [None, ''])[1]
    m = [x for x in re.findall(r'\b(M|W|D|H4|H1|M15|M5)\b', fav)]
    return '.'.join(dict.fromkeys(m)) if m else ('-' if t else '')

def linea(o):
    d = 'L' if o['dir'] == 'largo' else 'C'
    t = 'B' if o.get('ruptura') else 'R'
    lo, hi = sorted(o['zona'])
    objs = o['objetivos'] + [0]
    an = (o.get('anula') or {}).get('nivel', o['stop'])
    rup = (o.get('ruptura') or {}).get('nivel', 0) or 0
    return ','.join([o['activo'], d, t, num(lo), num(hi), num(o['stop']),
                     num(objs[0]), num(objs[1]), num(o['filtro']['nivel']), num(an), num(rup),
                     'S' if o.get('slplus') == 'estructural' else 'E', favor_h1(o.get('favor', '')),
                     marcos(o.get('favor', ''))])

def main():
    ops = json.load(open(sys.argv[1]))['operativas']
    hoy = sys.argv[2]
    sw = [o for o in ops if o['modo'] == 'swing' and o['desde'][:10] <= hoy <= o['hasta'][:10]]
    it = [o for o in ops if o['modo'] != 'swing' and o['fecha'] == hoy]
    out = []
    if sw:
        ini = min(o['desde'][:10] for o in sw).replace('-', '')
        fin = max(o['hasta'][:10] for o in sw).replace('-', '')
        hmS = min(o['desde'] for o in sw)[11:16].replace(':', '')
        out.append(f'CDB|S|{ini}|{fin}|{hmS}')
        out += [linea(o) for o in sw]
    if it:
        f = hoy.replace('-', '')
        hmI = min(o['desde'][11:16] for o in it).replace(':', '')
        out.append(f'CDB|I|{f}|{f}|{hmI}')
        out += [linea(o) for o in it]
        # Horas de los datos del día para cada activo del intradía (ventana de riesgo: 15/15, o 30/30 si son de importancia 3)
        datos = json.load(open(sys.argv[1])).get('datos', [])
        for a in sorted({o['activo'] for o in it}):
            imp = {}
            for d in datos:
                if d.get('fecha') != hoy or a not in (d.get('activos') or []):
                    continue
                if str(d.get('ev', '')).startswith('Hora citada'):
                    continue          # horas que el generador saca del «Cuándo» del análisis, no son datos
                h = d['hora'].replace(':', '')
                imp[h] = max(imp.get(h, 0), int(d.get('imp', 2)))
            if imp:
                out.append('DAT,' + a + ',' + ','.join(f'{h}:{imp[h]}' for h in sorted(imp)))
    print(';\n'.join(out))
    print(f'\n# swing: {len(sw)} operativas · intradía {hoy}: {len(it)} operativas', file=sys.stderr)

if __name__ == '__main__':
    main()
