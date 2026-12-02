"""(d) BIST günlük değişim referansı, son 60 işlem günü: 'Yahoo tek + tarih doğrulaması' (faz 1)
↔ resmî kapanış (İş Yatırım HisseTekil = bugünkü uzlaşmanın kaynaklarından biri). Salt okuma.
Sınıf: aynı (Yahoo barı var, ±%0,3 içinde → bugünkü uzlaşmayla aynı değer kilitlenir) ·
GİZLİ (Yahoo o günün barını vermiyor → faz 1'de değişim gizli kalır; bugün İş+TV ile gösteriliyordu) ·
YANLIŞ (Yahoo barı var ama resmî kapanıştan >%0,3 farklı → faz 1'de yanlış değişim; 0 olmalı)."""
import json, time, urllib.request
from datetime import datetime, timedelta, timezone
HISSE = ['TUPRS','THYAO','GARAN','AKBNK','YKBNK','ISCTR','HALKB','VAKBN','TCELL','BIMAS','MGROS','SAHOL','KCHOL','SISE','EREGL',
 'PETKM','PGSUS','ULKER','TAVHL','TOASO','FROTO','DOHOL','ASELS','TRALT','TRMET','EKGYO','NTHOL','CIMSA','AKCNS','LOGO','KRDMD',
 'ISDMR','TRENJ','ENJSA','AGHOL','ODAS','GESAN','HEKTS','MAVI','SASA','TSKB','KLNMA','OTKAR','VESBE','VESTL','ARCLK','SELEC','MPARK','GLDTR']
UA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
def j(u):
    for d in range(3):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read())
        except Exception as e: err = e; time.sleep(3)
    print("  HATA", u[:90], err); return None
TR = timezone(timedelta(hours=3))
bas = (datetime.now(TR) - timedelta(days=120)).strftime("%d-%m-%Y"); bit = datetime.now(TR).strftime("%d-%m-%Y")
bugun = datetime.now(TR).strftime("%Y-%m-%d")
top = {"ayni": 0, "gizli": 0, "yanlis": 0, "karsilastirilan": 0}; gizli, yanlis, maks = [], [], 0.0
for h in HISSE:
    y = j(f"https://query1.finance.yahoo.com/v8/finance/chart/{h}.IS?interval=1d&range=6mo")
    i = j(f"https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/HisseTekil?hisse={h}&startdate={bas}&enddate={bit}")
    time.sleep(0.5)
    if not y or not i: continue
    r = (y.get("chart") or {}).get("result") or []
    if not r: print(f"  {h}: Yahoo sonuç yok"); continue
    r = r[0]; ybar = {}
    for t, c in zip(r.get("timestamp") or [], (r.get("indicators", {}).get("quote") or [{}])[0].get("close") or []):
        ybar[datetime.fromtimestamp(t, TR).strftime("%Y-%m-%d")] = c
    resmi = {}
    for x in i.get("value") or []:
        g = str(x.get("HGDG_TARIH", ""))
        g = f"{g[6:10]}-{g[3:5]}-{g[0:2]}" if len(g) >= 10 and g[2] in "-./" else g[:10]
        if x.get("HG_KAPANIS"): resmi[g] = float(x["HG_KAPANIS"])   # düzeltilmemiş resmî kapanış (HGDG_ temettü düzeltmeli)
    if h == HISSE[0]: print("  örnek İş satırı:", (i.get("value") or [None])[0])
    gunler = sorted(g for g in resmi if g < bugun)[-60:]
    for g in gunler:
        top["karsilastirilan"] += 1
        c = ybar.get(g)
        if c is None: top["gizli"] += 1; gizli.append(f"{h} {g}"); continue
        f = abs(c - resmi[g]) / resmi[g]; maks = max(maks, f)
        if f <= 0.003: top["ayni"] += 1
        else: top["yanlis"] += 1; yanlis.append(f"{h} {g} Yahoo {c:.4f} resmî {resmi[g]}")
    print(f"  {h}: İş {len(resmi)} gün · Yahoo {len(ybar)} bar · son 60: {len(gunler)}")
print("ÖZET (d)", json.dumps(top), f"· en büyük sapma %{maks*100:.3f}")
print(f"GİZLİ ({len(gizli)}):", " | ".join(gizli[:80]))
print(f"YANLIŞ ({len(yanlis)}):", " | ".join(yanlis[:80]))
