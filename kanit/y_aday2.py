"""Düşük riskli adaylar: değer karşılaştırması + 30 istek dayanıklılık (salt okuma). 3 Ara 2026."""
import json,time,urllib.request,urllib.error
from datetime import datetime,timezone
H={"User-Agent":"Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)"}
def g(u):
    t=time.time()
    try: r=urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=20); return r.status,json.loads(r.read()),(time.time()-t)*1000
    except urllib.error.HTTPError as e: return e.code,None,(time.time()-t)*1000
    except Exception as e: return 0,str(e),(time.time()-t)*1000
print("saat",datetime.now(timezone.utc).isoformat())
b={s:float(g(f"https://data-api.binance.vision/api/v3/ticker/price?symbol={s}")[1]["price"]) for s in ["BTCUSDT","ETHUSDT"]}
for s,k in [("BTC","BTCUSDT"),("ETH","ETHUSDT")]:
    st,d,ms=g(f"https://api.gold-api.com/price/{s}"); print(f"gold-api {s}: {st} {ms:.0f}ms {d.get('price') if d else d} {d.get('updatedAt') if d else ''} · Binance {b[k]} · fark {(d['price']/b[k]-1)*100:+.3f}%")
y=g("https://query1.finance.yahoo.com/v8/finance/chart/USDTRY=X?interval=1d&range=1d")[1]["chart"]["result"][0]["meta"]["regularMarketPrice"]
st,d,ms=g("https://api.frankfurter.dev/v2/providers/ecb/rates?base=USD&quotes=TRY"); print("Frankfurter ECB USD/TRY",st,f"{ms:.0f}ms",d,"· Yahoo",y)
st,d,ms=g("https://api.frankfurter.dev/v2/rates?base=USD&quotes=TRY"); print("Frankfurter karışık USD/TRY",st,f"{ms:.0f}ms",d)
st,d,ms=g("https://api.frankfurter.dev/v2/providers/ecb"); print("ECB para birimleri:",st,(d or {}).get("currencies") if isinstance(d,dict) else str(d)[:300])
st,d,ms=g("https://open.er-api.com/v6/latest/USD"); r=d["rates"]; print("open.er-api kapsam:",{k:r.get(k) for k in ["TRY","KWD","QAR","SAR","AED","RUB","CNY"]},"sonraki güncelleme",d.get("time_next_update_utc"))
for ad,u in [("gold-api XAU","https://api.gold-api.com/price/XAU"),("Frankfurter ECB","https://api.frankfurter.dev/v2/providers/ecb/rates?base=USD&quotes=TRY"),("open.er-api","https://open.er-api.com/v6/latest/USD")]:
    s=[];t=time.time()
    for i in range(30): s.append(g(u)[0]); time.sleep(0.3)
    print(f"{ad} 30 istek/{time.time()-t:.0f} sn: 200={s.count(200)} diğer={[x for x in s if x!=200]}")
