# BIST kapanışı: Yahoo'da son fiyat zamanı (regularMarketTime) ve fiyatın ne zaman donduğu — SALT OKUMA.
# Mergen, 3 Ara 2026 (Orçun ~15:00Z hata bildirimi: BIST fiyatı 18:15'e dek akıyor, değişim 18:00'de soluklaşıyor).
import json, time, urllib.request, datetime as dt
SEM = ['THYAO.IS', 'GARAN.IS', 'ASELS.IS', 'BIMAS.IS', 'XU100.IS']
TR = dt.timezone(dt.timedelta(hours=3))
def get(u):
    r = urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(r, timeout=20) as f: return json.load(f)
def tsi(t): return dt.datetime.fromtimestamp(t, TR).strftime('%Y-%m-%d %H:%M:%S') if t else None
son = {}
bitis = time.time() + int(__import__('os').environ.get('SURE_SN', '1500'))
while time.time() < bitis:
    simdi = dt.datetime.now(TR).strftime('%H:%M:%S')
    for s in SEM:
        try:
            m = get(f'https://query1.finance.yahoo.com/v8/finance/chart/{s}?interval=1m&range=1d')['chart']['result'][0]['meta']
            k = (m.get('regularMarketPrice'), m.get('regularMarketTime'))
            if son.get(s) != k:
                print(f'{simdi} {s} fiyat {k[0]} regularMarketTime {tsi(k[1])}', flush=True)
                son[s] = k
        except Exception as e:
            print(f'{simdi} {s} hata {e}', flush=True)
    time.sleep(30)
# Son bar zamanları (bugün 1m) + arife 28 Eki 2026 (5m, 60g)
for s in SEM[:3]:
    try:
        r = get(f'https://query1.finance.yahoo.com/v8/finance/chart/{s}?interval=1m&range=1d')['chart']['result'][0]
        ts = [t for t, c in zip(r['timestamp'], r['indicators']['quote'][0]['close']) if c is not None]
        print(f'BUGUN {s} son 4 bar: {[tsi(t) for t in ts[-4:]]}', flush=True)
    except Exception as e: print('bugun hata', s, e)
    try:
        r = get(f'https://query1.finance.yahoo.com/v8/finance/chart/{s}?interval=5m&range=60d')['chart']['result'][0]
        ts = [t for t, c in zip(r['timestamp'], r['indicators']['quote'][0]['close']) if c is not None]
        for gun in ['2026-10-28', '2026-10-27', '2026-12-02']:
            g = [t for t in ts if tsi(t).startswith(gun)]
            print(f'5m {s} {gun}: ilk {tsi(g[0]) if g else None} son {tsi(g[-1]) if g else None} bar {len(g)}', flush=True)
    except Exception as e: print('5m hata', s, e)
