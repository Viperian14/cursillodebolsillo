"""Prueba (no publica nada): ¿se pueden leer desde GitHub las fuentes que publican antes que las API?"""
import os, urllib.request, json, gzip
EIA = os.environ.get('EIA_KEY', '')
URLS = [
    'https://ir.eia.gov/ngs/wngsr.json',
    'https://ir.eia.gov/ngs/ngs.html',
    'https://ir.eia.gov/wpsr/table1.csv',
    'https://ir.eia.gov/wpsr/table4.csv',
    'https://ir.eia.gov/wpsr/overview.pdf',
    'https://ir.eia.gov/wpsr/wpsrsummary.pdf',
    'https://www.eia.gov/petroleum/supply/weekly/',
    'https://www.eia.gov/naturalgas/storage/dashboard/',
    'https://www.census.gov/retail/marts/www/marts_current.pdf',
    'https://api.census.gov/data/timeseries/eits/marts?get=cell_value,time_slot_id,category_code,data_type_code,seasonally_adj&time=from+2026-09',
    'https://www.federalreserve.gov/releases/g17/current/default.htm',
    'https://www.federalreserve.gov/datadownload/Output.aspx?rel=G17&series=dba5a2fca95a8c6106bc8bf1ff2b5bb5&lastobs=3&from=&to=&filetype=csv&label=include&layout=seriescolumn',
    'https://www.bls.gov/news.release/ppi.nr0.htm',
    'https://api.data.abs.gov.au/data/ABS,LF,1.0.0/M2.3.1599.20.AUS.M?startPeriod=2026-08&format=jsondata',
    'https://www.abs.gov.au/statistics/labour/employment-and-unemployment/labour-force-australia/latest-release',
]
for u in URLS:
    try:
        req = urllib.request.Request(u, headers={'User-Agent': 'cdb-actuales (cursillodebolsillo.com)', 'Accept-Encoding': 'gzip'})
        with urllib.request.urlopen(req, timeout=40) as r:
            b = r.read()
            if r.headers.get('Content-Encoding') == 'gzip':
                b = gzip.decompress(b)
            print('\n### OK', r.status, u, '| Last-Modified:', r.headers.get('Last-Modified'), '| bytes', len(b))
            if b[:4] != b'%PDF':
                print(b[:900].decode('utf-8', 'replace'))
    except Exception as ex:
        print('\n### FALLO', u, '→', ex)
