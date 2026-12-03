"""T2 teyit: ikinci ölçüm turu (salt okuma). Fark/gecikme/hata, k kararlılığı, kapalı piyasa/hafta sonu, ECB doğrudan. 3 Ara 2026."""
import json,time,statistics as st,urllib.request,urllib.error,re
from datetime import datetime,timezone
H={"User-Agent":"Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)"}
def g(u,raw=False):
    t=time.time()
    try: r=urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=15); b=r.read(); return r.status,(b if raw else json.loads(b)),(time.time()-t)*1000
    except urllib.error.HTTPError as e: return e.code,e.read()[:300],(time.time()-t)*1000
    except Exception as e: return 0,str(e)[:200],(time.time()-t)*1000
now=datetime.now(timezone.utc); print("saat",now.isoformat())
YH={"n":0,"hata":[]}
def ymeta(s):
    for dene in range(3):
        st_,d,ms=g(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?interval=1d&range=1d"); YH["n"]+=1
        try:
            m=d["chart"]["result"][0]["meta"]; return m["regularMarketPrice"],datetime.fromtimestamp(m["regularMarketTime"],timezone.utc).strftime('%H:%M:%SZ')
        except Exception: YH["hata"].append((YH["n"],st_)); time.sleep(5)
    return float('nan'),'-' 
print("== 1) Metal: k = spot/vadeli, 5 tur x 60 sn")
P={"GC=F":"XAU","SI=F":"XAG","PL=F":"XPT","PA=F":"XPD","HG=F":"HG"}
ks={p:[] for p in P}; lat=[]; hata=0
for tur in range(5):
    for f,s in P.items():
        a,b,ms=g(f"https://api.gold-api.com/price/{s}"); lat.append(ms)
        if a!=200: hata+=1; continue
        y,yt=ymeta(f); k=b["price"]/y; ks[f].append(k)
        if tur in (0,4): print(f"  t{tur} {s}: spot {b['price']:.4f} ({b.get('updatedAt')}) · vadeli {y} ({yt}) · k {k:.5f}")
    if tur<4: time.sleep(60)
for f in P: print(f"  {P[f]} k ort {st.mean(ks[f]):.5f} oynaklık(maks-min) {(max(ks[f])-min(ks[f]))*100:.3f} puan")
print(f"  gold-api gecikme ms: medyan {st.median(lat):.0f} p95 {sorted(lat)[int(len(lat)*.95)-1]:.0f} maks {max(lat):.0f} · hata {hata}/{len(lat)}")
print("== 2) gold-api tazelik: aynı sembolü 10 kez 3 sn arayla — updatedAt ilerliyor mu")
u=[]
for i in range(10): u.append(g("https://api.gold-api.com/price/XAU")[1].get("updatedAt")); time.sleep(3)
print("  ",u)
print("== 3) gold-api kapalı piyasa / hafta sonu: geçmiş ucu anahtarsız açık mı")
for url in ["https://api.gold-api.com/history?symbol=XAU&startTimestamp=1795996800&endTimestamp=1796083200&groupBy=hour",
            "https://api.gold-api.com/history/XAU?start=2026-11-28&end=2026-11-29",
            "https://api.gold-api.com/ohlc/XAU?date=2026-11-28",
            "https://api.gold-api.com/price/XAU/20261128"]:
    a,b,ms=g(url); print("  ",url.split('.com')[1][:60],a,str(b)[:250])
print("  bilinmeyen sembol:",g("https://api.gold-api.com/price/XXX")[:2])
print("== 4) ECB doğrudan (resmî XML) + Frankfurter-ECB hafta sonu/tatil tarihi")
a,b,ms=g("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml",raw=True)
if a==200:
    x=b.decode(); tarih=re.search(r"time='([\d-]+)'",x).group(1); r=dict(re.findall(r"currency='(\w+)' rate='([\d.]+)'",x))
    usdtry=float(r['TRY'])/float(r['USD']); y,_=ymeta("USDTRY=X")
    print(f"  ECB XML {a} {ms:.0f} ms {len(b)} bayt · tarih {tarih} · USD/TRY {usdtry:.4f} · Yahoo {y} · fark {(usdtry/y-1)*100:+.3f}%")
    for c in ["EUR","GBP","CHF","JPY","CNY","AUD","CAD","DKK","NOK","SEK"]:
        e=usdtry*float(r['USD'])/float(r[c]) if c!='EUR' else float(r['TRY']); yy,_=ymeta(f"{c}TRY=X"); print(f"    {c}/TRY ECB {e:.4f} · Yahoo {yy} · fark {(e/yy-1)*100:+.3f}%")
    for c,peg in [("AED",3.6725),("SAR",3.75),("QAR",3.64)]:
        yy,_=ymeta(f"{c}TRY=X"); print(f"    {c}/TRY sabit {usdtry/peg:.4f} · Yahoo {yy} · fark {(usdtry/peg/yy-1)*100:+.3f}%")
else: print("  ECB XML",a,b)
for d in ["2026-11-28","2026-11-29","2026-11-30","2025-12-25","2025-12-26","2026-01-01"]:
    a,b,ms=g(f"https://api.frankfurter.dev/v2/providers/ecb/rates?base=USD&quotes=TRY&date={d}"); print(f"  Frankfurter-ECB istek {d} → {a} {b}")
print("== 5) Kripto: gold-api BTC/ETH vs Binance, 5 örnek")
for i in range(5):
    bb={s:float(g(f'https://data-api.binance.vision/api/v3/ticker/price?symbol={s}USDT')[1]['price']) for s in ['BTC','ETH']}
    gg={s:g(f'https://api.gold-api.com/price/{s}')[1] for s in ['BTC','ETH']}
    print("  ",{s:f"{(gg[s]['price']/bb[s]-1)*100:+.3f}% ({gg[s]['updatedAt']})" for s in bb}); time.sleep(5)

print("== 6) Yahoo bu koşuda: istek",YH["n"],"hata (sıra, HTTP):",YH["hata"])

print("== 7) GÜNLÜK DEĞİŞİM % karşılaştırması (Orçun ölçütü ≤0,10 puan) — TV yalnız test referansı")
def bars(sym, rng="2d", iv="5m"):
    a,d,ms=g(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={iv}&range={rng}")
    r=d["chart"]["result"][0]; return r["timestamp"], r["indicators"]["quote"][0]["close"], r["meta"]
def gece(ts,cl,mid):
    v=[c for t,c in zip(ts,cl) if c and mid-600 <= t+300 <= mid+600]
    if v: return st.median(v)
    best=min((abs(t-mid),c) for t,c in zip(ts,cl) if c); return best[1]
nowt=time.time(); d0=datetime.now(timezone.utc).replace(hour=21,minute=0,second=0,microsecond=0)
mid=(d0.timestamp()-86400) if d0.timestamp()>nowt else d0.timestamp()
print("  TR 00:00 =",datetime.fromtimestamp(mid,timezone.utc).isoformat())
def tv(sym):
    a,d,ms=g(f"https://scanner.tradingview.com/symbol?symbol={sym}&fields=close,change,change_abs,open,prev_close_price")
    return d if a==200 else (a,str(d)[:120])
try:
    tsF,clF,mF=bars("USDTRY=X"); fx_mid=gece(tsF,clF,mid); fx_now=mF["regularMarketPrice"]
    print(f"  USDTRY şimdi {fx_now} · TR00:00 {fx_mid:.4f} · Yahoo önceki kapanış {mF.get('chartPreviousClose')}")
    for fut,sp,tvs in [("GC=F","XAU","OANDA:XAUUSD"),("SI=F","XAG","OANDA:XAGUSD"),("HG=F","HG","COMEX:HG1!")]:
        ts,cl,m=bars(fut); f_mid=gece(ts,cl,mid); f_now=m["regularMarketPrice"]; f_prev=m.get("chartPreviousClose")
        s_now=g(f"https://api.gold-api.com/price/{sp}")[1]["price"]; k_now=s_now/f_now
        a_usd=(f_now/f_mid-1)*100; a_tl=(f_now*fx_now/(f_mid*fx_mid)-1)*100
        b_usd=(s_now/(f_mid*k_now)-1)*100
        b_lock={kl:(s_now/(f_mid*kl)-1)*100 for kl in ([0.99301,0.99322] if sp=="XAU" else [0.99713,0.99664] if sp=="XAG" else [0.98791,0.98880])}
        t=tv(tvs)
        print(f"  {sp}: vadeli şimdi {f_now} TR00:00 {f_mid:.3f} (Yahoo önceki kapanış {f_prev}) · spot {s_now:.3f} k {k_now:.5f}")
        print(f"     (a) bugünkü yol USD {a_usd:+.3f}% · TL(gram) {a_tl:+.3f}% | (b) gold-api, k şimdi {b_usd:+.3f}% · k sabah kilitli {', '.join(f'{v:+.3f}%' for v in b_lock.values())} | vadeli önceki kapanışa göre {(f_now/f_prev-1)*100 if f_prev else float('nan'):+.3f}%")
        print(f"     (c) TV {tvs}: {t}")
    t=tv("FX_IDC:XAUTRYG"); print("  (c) TV FX_IDC:XAUTRYG (gram altın TL):",t)
    t2=tv("FX_IDC:USDTRY"); print("  (c) TV FX_IDC:USDTRY:",t2)
except Exception as e: print("  bölüm 7 hata:",repr(e)[:200])

print("== 8) Referans saati etkisi: aynı vadeli serisi, farklı gün başlangıçları ile değişim (TV farkının kaynağı)")
try:
    ts,cl,m=bars("GC=F"); f_now=m["regularMarketPrice"]; s_now=g("https://api.gold-api.com/price/XAU")[1]["price"]
    for etiket,ofs in [("TR 00:00 (21:00Z, uygulama)",0),("22:00Z (NY 17:00, OANDA/TV gün başı)",3600),("23:00Z (CME yeniden açılış)",7200)]:
        ref=gece(ts,cl,mid+ofs); print(f"  {etiket}: ref {ref:.3f} → vadeli değişim {(f_now/ref-1)*100:+.3f}%")
    for sym in ["OANDA:XAUUSD","TVC:GOLD","FX_IDC:XAUUSD","OANDA:XAGUSD","TVC:SILVER","FX_IDC:XAUTRYG","FX_IDC:XAUTRY","OANDA:XAUTRY"]:
        print(f"  TV {sym}: {tv(sym)}")
    print(f"  (bilgi) gold-api XAU şimdi {s_now} · TV OANDA:XAUUSD close ile fark ölçümü yukarıdaki close'a göre")
except Exception as e: print("  bölüm 8 hata:",repr(e)[:200])
