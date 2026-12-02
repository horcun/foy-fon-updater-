"""Ölçüm 1: uç biçimleri + TEFAS hız sınırı + ALTINS1 İş Yatırım geçmişi. Salt okuma."""
import json, time, urllib.request, urllib.error
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"
def get(u, data=None, h=None):
    t = time.time(); hh = {"User-Agent": UA}; hh.update(h or {})
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, data=data, headers=hh), timeout=25)
        return r.status, r.read(), (time.time()-t)*1000, dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), (time.time()-t)*1000, dict(e.headers)
    except Exception as e:
        return 0, str(e).encode(), (time.time()-t)*1000, {}
TH = {"Content-Type": "application/json", "Origin": "https://www.tefas.gov.tr"}
def gecmis(kod, periyod):
    return get("https://www.tefas.gov.tr/api/funds/fonFiyatBilgiGetir",
               json.dumps({"fonKodu": kod, "dil": "TR", "periyod": periyod}).encode(),
               dict(TH, Referer=f"https://www.tefas.gov.tr/tr/fon-detayli-analiz?fonKod={kod}"))
def liste(tip, gun):
    b = {"dil":"TR","fonTipi":tip,"fonKod":None,"fonGrup":None,"basTarih":gun,"bitTarih":gun,"fonTurAciklama":None,"fonTurKod":None,"fonUnvanTip":None,"kurucuKod":None,"sfonTurKod":None}
    return get("https://www.tefas.gov.tr/api/funds/fonGnlBlgSiraliGetirDosya", json.dumps(b).encode(),
               dict(TH, Referer=f"https://www.tefas.gov.tr/tr/fon-verileri?fundType={tip}"))
def ozet(st, b, ms, hd):
    try:
        d = json.loads(b); L = d.get("resultList") or []
        return f"HTTP {st} · {ms:.0f} ms · {len(b)} B · {len(L)} satır · {(L[0].get('tarih'), L[-1].get('tarih')) if L else d}"
    except Exception:
        return f"HTTP {st} · {ms:.0f} ms · {b[:220]!r} · retry-after={hd.get('Retry-After')}"

print("=== 1) İş Yatırım ALTINS1 anlık + geçmiş")
st, b, ms, hd = get("https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/OneEndeks?endeks=ALTINS1", h={"Accept": "application/json"})
print(f"  OneEndeks: HTTP {st} · {ms:.0f} ms · {b[:400]!r}")
arsiv = json.loads(get("https://raw.githubusercontent.com/horcun/foy-fon-updater-/main/gecmis/ALTINS1.json")[1])["daily"]
for ad, u in [
    ("HisseTekil", "https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/HisseTekil?hisse=ALTINS1&startdate=01-10-2026&enddate=02-12-2026"),
    ("HisseTekil-5y", "https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/HisseTekil?hisse=ALTINS1&startdate=01-12-2021&enddate=02-12-2026"),
]:
    st, b, ms, hd = get(u, h={"Accept": "application/json"})
    print(f"  {ad}: HTTP {st} · {ms:.0f} ms · {len(b)} B · {b[:500]!r}")
    try:
        v = json.loads(b).get("value") or []
        print(f"    {len(v)} satır · ilk {v[0] if v else '-'}")
        print(f"    son {v[-1] if v else '-'}")
        if ad == "HisseTekil":
            esit = fark = 0
            for r in v:
                g = str(r.get("HGDG_TARIH", ""))[:10]
                # tarih biçimi dd-mm-yyyy olabilir
                if len(g) == 10 and g[2] == '-': g = f"{g[6:10]}-{g[3:5]}-{g[0:2]}"
                k = r.get("HGDG_KAPANIS")
                if g in arsiv:
                    if k is not None and abs(float(k) - arsiv[g]) < 1e-9: esit += 1
                    else:
                        fark += 1; print(f"    FARK {g}: İş {k} · arşiv {arsiv[g]}")
            eksik = [g for g in arsiv if g >= "2026-10-01" and g not in {(str(r.get('HGDG_TARIH',''))[:10]) for r in v}]
            print(f"    arşivle: eşit {esit} · fark {fark} · arşivde olup İş'te tarih eşleşmeyen {len(eksik)} (ilk 5: {eksik[:5]})")
    except Exception as e:
        print("    çözümlenemedi:", e)

print("=== 2) TEFAS uç biçimleri (istekler arası 4 sn)")
for ad, f in [("liste YAT bugün", lambda: liste("YAT", time.strftime("%Y%m%d"))),
              ("liste EMK bugün", lambda: liste("EMK", time.strftime("%Y%m%d"))),
              ("geçmiş AEH(EMK) p1", lambda: gecmis("AEH", 1)),
              ("geçmiş ARL p60", lambda: gecmis("ARL", 60)),
              ("geçmiş ARL p3", lambda: gecmis("ARL", 3)),
              ("geçmiş ARL p6", lambda: gecmis("ARL", 6)),
              ("geçmiş TTE p36", lambda: gecmis("TTE", 36))]:
    time.sleep(4)
    print(f"  {ad}: {ozet(*f())}")

print("=== 3) TEFAS hız: 3 sn / 2 sn / 1 sn / 0,5 sn aralıklarla 12'şer istek (geçmiş, p1, fon sırayla)")
kodlar = ["ARL","TTE","AFT","IPB","YAC","TI2","GSP","MAC","NNF","IJP","AES","TCD"]
for ara in [3, 2, 1, 0.5]:
    time.sleep(20)
    sonuc = []
    for k in kodlar:
        st, b, ms, hd = gecmis(k, 1); sonuc.append(st)
        if st == 429 and len(sonuc) == 1 or (st == 429 and sonuc.count(429) == 1):
            print(f"    ilk 429 gövdesi: {b[:220]!r} · başlıklar: { {x: hd[x] for x in hd if x.lower() in ('retry-after','x-ratelimit-remaining','x-ratelimit-reset','ratelimit-reset')} }")
        time.sleep(ara)
    print(f"  aralık {ara} sn: {sonuc}")
    if 429 in sonuc:
        for bek in [10, 20, 40, 80, 160]:
            time.sleep(bek)
            st = gecmis("ARL", 1)[0]
            print(f"    +{bek} sn bekleme sonrası: {st}")
            if st == 200: break
