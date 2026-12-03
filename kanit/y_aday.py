"""Yedek fiyat kaynağı adayları — gerçek istek (salt okuma): durum, süre, veri zamanı, oran sınırı başlıkları,
birincil kaynakla (Yahoo/Binance) değer karşılaştırması. 3 Ara 2026."""
import json, time, urllib.request, urllib.error
from datetime import datetime, timezone
UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", "Accept": "application/json"}
def get(u, h=None, raw=False):
    t = time.time(); hh = dict(UA); hh.update(h or {})
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=hh), timeout=20); b = r.read()
        return r.status, (b if raw else json.loads(b)), (time.time()-t)*1000, {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:200], (time.time()-t)*1000, {k.lower(): v for k, v in e.headers.items()}
    except Exception as e:
        return 0, str(e)[:200], (time.time()-t)*1000, {}
def rl(h): return {k: v for k, v in h.items() if 'rate' in k or 'limit' in k or k in ('retry-after', 'cache-control', 'age')}
def yahoo(sym):
    s, d, ms, h = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=1d")
    try: m = d["chart"]["result"][0]["meta"]; return m.get("regularMarketPrice"), datetime.fromtimestamp(m["regularMarketTime"], timezone.utc).isoformat()
    except Exception: return None, None
print("saat", datetime.now(timezone.utc).isoformat())
def satir(ad, s, ms, h, deger, zaman, ref):
    fark = f"{(deger/ref-1)*100:+.3f}%" if deger and ref else "-"
    print(f"  {ad}: HTTP {s} · {ms:.0f} ms · değer {deger} · veri zamanı {zaman} · birincile fark {fark} · {rl(h)}")

print("=== KRİPTO (BTC/USD) — birincil Binance")
s, d, ms, h = get("https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT"); ref = float(d["price"]) if s == 200 else None
satir("Binance api", s, ms, h, ref, "-", ref)
s, d, ms, h = get("https://data-api.binance.vision/api/v3/ticker/price?symbol=BTCUSDT"); satir("Binance vision", s, ms, h, float(d["price"]) if s == 200 else None, "-", ref)
s, d, ms, h = get("https://api.exchange.coinbase.com/products/BTC-USD/ticker"); satir("Coinbase Exchange", s, ms, h, float(d["price"]) if s == 200 else None, d.get("time") if s == 200 else "-", ref)
s, d, ms, h = get("https://api.coinbase.com/v2/prices/BTC-USD/spot"); satir("Coinbase v2 spot", s, ms, h, float(d["data"]["amount"]) if s == 200 else None, "-", ref)
s, d, ms, h = get("https://api.kraken.com/0/public/Ticker?pair=XBTUSD"); satir("Kraken", s, ms, h, float(list(d["result"].values())[0]["c"][0]) if s == 200 and d.get("result") else None, "-", ref)
s, d, ms, h = get("https://www.bitstamp.net/api/v2/ticker/btcusd/"); satir("Bitstamp", s, ms, h, float(d["last"]) if s == 200 else None, d.get("timestamp") if s == 200 else "-", ref)
s, d, ms, h = get("https://www.okx.com/api/v5/market/ticker?instId=BTC-USDT"); satir("OKX", s, ms, h, float(d["data"][0]["last"]) if s == 200 and d.get("data") else None, "-", ref)
s, d, ms, h = get("https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd,try&include_last_updated_at=true"); satir("CoinGecko (anahtarsız)", s, ms, h, d.get("bitcoin", {}).get("usd") if s == 200 else None, d.get("bitcoin", {}).get("last_updated_at") if s == 200 else d, ref)
s, d, ms, h = get("https://api.coincap.io/v2/assets/bitcoin"); satir("CoinCap v2", s, ms, h, float(d["data"]["priceUsd"]) if s == 200 else None, d.get("timestamp") if s == 200 else d, ref)
s, d, ms, h = get("https://api.btcturk.com/api/v2/ticker?pairSymbol=BTCUSDT"); satir("BtcTurk", s, ms, h, float(d["data"][0]["last"]) if s == 200 and d.get("data") else None, "-", ref)

print("=== DÖVİZ (USD/TRY, EUR/TRY) — birincil Yahoo")
ry, ty = yahoo("USDTRY=X"); re_, te = yahoo("EURTRY=X"); print(f"  Yahoo USDTRY {ry} ({ty}) · EURTRY {re_} ({te})")
s, d, ms, h = get("https://www.tcmb.gov.tr/kurlar/today.xml", raw=True)
if s == 200:
    import xml.etree.ElementTree as ET; x = ET.fromstring(d); tarih = x.attrib.get("Tarih")
    kur = {c.attrib["Kod"]: c for c in x.findall("Currency")}
    usd = float(kur["USD"].find("ForexSelling").text); satir("TCMB today.xml USD (döviz satış)", s, ms, h, usd, tarih, ry)
    print("    TCMB kodları:", sorted(kur.keys()), "· KWD/QAR/SAR/AED/RUB/CNY var mı:", {k: k in kur for k in ["KWD","QAR","SAR","AED","RUB","CNY"]})
else: satir("TCMB today.xml", s, ms, h, None, d, ry)
s, d, ms, h = get("https://api.frankfurter.app/latest?from=USD&to=TRY"); satir("Frankfurter (ECB)", s, ms, h, d.get("rates", {}).get("TRY") if s == 200 else None, d.get("date") if s == 200 else d, ry)
s, d, ms, h = get("https://open.er-api.com/v6/latest/USD"); satir("open.er-api", s, ms, h, d.get("rates", {}).get("TRY") if s == 200 else None, d.get("time_last_update_utc") if s == 200 else d, ry)
s, d, ms, h = get("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json"); satir("fawazahmed0 currency-api", s, ms, h, d.get("usd", {}).get("try") if s == 200 else None, d.get("date") if s == 200 else d, ry)
s, d, ms, h = get("https://api.btcturk.com/api/v2/ticker?pairSymbol=USDTTRY"); satir("BtcTurk USDT/TRY (kripto, dolar değil)", s, ms, h, float(d["data"][0]["last"]) if s == 200 and d.get("data") else None, "-", ry)

print("=== EMTİA (altın ons USD) — birincil Yahoo GC=F (+ gold-api spot oranı)")
rg, tg = yahoo("GC=F"); print(f"  Yahoo GC=F {rg} ({tg})")
for sym in ["XAU", "XAG", "XPT", "XPD", "HG"]:
    s, d, ms, h = get(f"https://api.gold-api.com/price/{sym}"); satir(f"gold-api {sym}", s, ms, h, d.get("price") if s == 200 else None, d.get("updatedAt") if s == 200 else d, rg if sym == "XAU" else None)
s, d, ms, h = get("https://api.exchange.coinbase.com/products/PAXG-USD/ticker"); satir("PAXG (tokenize altın, Coinbase) — vekil", s, ms, h, float(d["price"]) if s == 200 else None, d.get("time") if s == 200 else "-", rg)

print("=== ABD HİSSE (AAPL) — birincil Yahoo")
ra, ta = yahoo("AAPL"); print(f"  Yahoo AAPL {ra} ({ta})")
s, d, ms, h = get("https://stooq.com/q/l/?s=aapl.us&f=sd2t2ohlcv&h&e=json"); satir("Stooq (belgesiz CSV/JSON)", s, ms, h, (d.get("symbols") or [{}])[0].get("close") if s == 200 else None, "-", ra)

print("=== BIST (THYAO) — birincil Yahoo .IS")
rt, tt = yahoo("THYAO.IS"); print(f"  Yahoo THYAO.IS {rt} ({tt})")
print("  (ücretsiz anahtarsız resmî kaynak yok — lisanslı dağıtıcı gerekir; burada istek atılmadı)")

print("=== 5 dk'da 30 istek dayanıklılığı (Coinbase, Kraken, TCMB) — 10 sn arayla")
for ad, u in [("Coinbase", "https://api.exchange.coinbase.com/products/BTC-USD/ticker"), ("Kraken", "https://api.kraken.com/0/public/Ticker?pair=XBTUSD")]:
    d = []
    for i in range(10): d.append(get(u)[0]); time.sleep(1)
    print(f"  {ad} 10 istek/10 sn: {d}")
