import re, actualizar_actuales as a
def ver(n, u, pat=None, k=500):
    try:
        b = a.http_bytes(u)
        t = b.decode('utf-8', 'replace') if pat == 'RAW' else a.texto_html(b)
        if pat and pat != 'RAW':
            m = re.search(pat, t, re.I); t = t[max(0, m.start()-150):m.start()+k] if m else '(no está: %s) %s' % (pat, t[:200])
        print('## OK', n, '|', t[:k + 150].replace('\n', ' '))
    except Exception as ex:
        print('## FALLO', n, ex)
ver('BoE Bank Rate', 'https://www.bankofengland.co.uk/monetary-policy/the-interest-rate-bank-rate', r'Current Bank Rate')
ver('BoE RSS noticias', 'https://www.bankofengland.co.uk/rss/news', 'RAW', 900)
ver('BoE IADB', 'https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom=01/Nov/2026&Dateto=now&SeriesCodes=IUDBEDR&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N', 'RAW', 400)
ver('BoE resumen nov', 'https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/2026/november-2026', r'voted', 400)
ver('BCE RSS', 'https://www.ecb.europa.eu/rss/press.html', 'RAW', 1500)
ver('BCE API DFR', 'https://data-api.ecb.europa.eu/service/data/FM/D.U2.EUR.4F.KR.DFR.LEV?lastNObservations=2&format=csvdata', 'RAW', 600)
ver('BoJ RSS', 'https://www.boj.or.jp/en/rss/whatsnew.xml', 'RAW', 1500)
ver('BoJ decisiones', 'https://www.boj.or.jp/en/mopo/mpmdeci/state_2026/index.htm', r'Statement on Monetary Policy', 600)
