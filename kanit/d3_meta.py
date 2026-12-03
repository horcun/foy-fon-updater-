"""(d3) Seans içi: Yahoo günlük barı vs Yahoo meta önceki kapanışı (range=1d) vs resmî kapanış (İş HG_KAPANIS),
beklenen önceki seans için. Faz 1'de yalnız Yahoo kalınca bar boşsa meta yedek olabilir mi? Salt okuma."""
import json, time, urllib.request
from datetime import datetime, timedelta, timezone
TR = timezone(timedelta(hours=3))
HISSE = ['TUPRS','THYAO','GARAN','AKBNK','YKBNK','ISCTR','HALKB','VAKBN','TCELL','BIMAS','MGROS','SAHOL','KCHOL','SISE','EREGL',
 'PETKM','PGSUS','ULKER','TAVHL','TOASO','FROTO','DOHOL','ASELS','TRALT','TRMET','EKGYO','NTHOL','CIMSA','AKCNS','LOGO','KRDMD',
 'ISDMR','TRENJ','ENJSA','AGHOL','ODAS','GESAN','HEKTS','MAVI','SASA','TSKB','KLNMA','OTKAR','VESBE','VESTL','ARCLK','SELEC','MPARK']
def j(u):
    try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}), timeout=30).read())
    except Exception as e: return None
simdi = datetime.now(TR); bugun = simdi.strftime("%Y-%m-%d")
print("saat (TSİ):", simdi.isoformat())
s = {"bar_dolu": 0, "bar_bos": 0, "meta_esit": 0, "meta_farkli": 0, "meta_yok": 0}; ornek = []
for h in HISSE:
    y = j(f"https://query1.finance.yahoo.com/v8/finance/chart/{h}.IS?interval=1d&range=10d")
    y1 = j(f"https://query1.finance.yahoo.com/v8/finance/chart/{h}.IS?interval=1d&range=1d")
    i = j(f"https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/HisseTekil?hisse={h}&startdate={(simdi-timedelta(days=12)).strftime('%d-%m-%Y')}&enddate={simdi.strftime('%d-%m-%Y')}")
    time.sleep(0.4)
    if not (y and y1 and i): print(h, "veri yok"); continue
    resmi = {}
    for x in i.get("value") or []:
        g = str(x.get("HGDG_TARIH", "")); g = f"{g[6:10]}-{g[3:5]}-{g[0:2]}"
        if x.get("HG_KAPANIS"): resmi[g] = float(x["HG_KAPANIS"])
    onceki = max([g for g in resmi if g < bugun] or [None])
    r = y["chart"]["result"][0]
    bar = {datetime.fromtimestamp(t, TR).strftime("%Y-%m-%d"): c for t, c in zip(r.get("timestamp") or [], r["indicators"]["quote"][0].get("close") or [])}
    m = y1["chart"]["result"][0]["meta"]
    mp = m.get("chartPreviousClose") or m.get("previousClose")
    b = bar.get(onceki)
    s["bar_dolu" if b is not None else "bar_bos"] += 1
    if mp is None: s["meta_yok"] += 1
    elif abs(mp - resmi[onceki]) / resmi[onceki] <= 0.003: s["meta_esit"] += 1
    else: s["meta_farkli"] += 1; ornek.append(f"{h} meta {mp} resmî {resmi[onceki]}")
    if h in ("THYAO", "ASELS"): print(f"  {h}: önceki seans {onceki} resmî {resmi[onceki]} · bar {b} · meta chartPreviousClose {m.get('chartPreviousClose')} previousClose {m.get('previousClose')} · regularMarketPrice {m.get('regularMarketPrice')}")
print("ÖZET (d3)", json.dumps(s), "· meta farklı örnek:", ornek[:15])
