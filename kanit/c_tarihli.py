"""(c) Geçmiş tarihli fon alımı: yeni yol (fonFiyatBilgiGetir, o günün satırı) ↔ TEFAS sitesinin
fon verileri sorgusu (fonGnlBlgSiraliGetirDosya, fonKod + aynı gün). 24 fon × 3 tarih. Salt okuma."""
import json, time, urllib.request, urllib.error
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"
def post(u, body, ref):
    for d in range(4):
        req = urllib.request.Request(u, data=json.dumps(body).encode(), headers={"User-Agent": UA,
              "Content-Type": "application/json", "Origin": "https://www.tefas.gov.tr", "Referer": ref})
        try:
            with urllib.request.urlopen(req, timeout=25) as r: return json.loads(r.read()).get("resultList") or []
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(30 * (d + 1)); continue
            return None
        except Exception: time.sleep(5)
    return None
GIST = "https://gist.githubusercontent.com/horcun/a507936dc7a68ae1f9e49c5e4c7e2190/raw/"
_y = json.loads(urllib.request.urlopen(GIST + "foy-fonlar.json", timeout=20).read())
_e = json.loads(urllib.request.urlopen(GIST + "foy-emeklilik.json", timeout=20).read())
# Belirlenimci seçim: listeden eşit aralıklı 16 yatırım + 8 emeklilik fonu
FONLAR = [(s[0], "YAT") for s in _y[::max(1, len(_y) // 16)][:16]] + [(s[0], "EMK") for s in _e[::max(1, len(_e) // 8)][:8]]
print("seçilen:", " ".join(f"{k}/{t}" for k, t in FONLAR))
TARIHLER = [("2026-03-16", 12), ("2026-07-01", 6), ("2026-11-20", 1)]   # (gün, uygulamanın seçeceği periyot)
esit = fark = yok_iki = yok_yeni = yok_site = 0; satir = []
for kod, tip in FONLAR:
    for gun, p in TARIHLER:
        g = post("https://www.tefas.gov.tr/api/funds/fonFiyatBilgiGetir", {"fonKodu": kod, "dil": "TR", "periyod": p},
                 f"https://www.tefas.gov.tr/tr/fon-detayli-analiz?fonKod={kod}")
        time.sleep(2)
        yeni = next((x["fiyat"] for x in (g or []) if x.get("tarih", "")[:10] == gun), None)
        s = post("https://www.tefas.gov.tr/api/funds/fonGnlBlgSiraliGetirDosya",
                 {"dil":"TR","fonTipi":tip,"fonKod":kod,"fonGrup":None,"basTarih":gun.replace("-",""),"bitTarih":gun.replace("-",""),
                  "fonTurAciklama":None,"fonTurKod":None,"fonUnvanTip":None,"kurucuKod":None,"sfonTurKod":None},
                 f"https://www.tefas.gov.tr/tr/fon-verileri?fundType={tip}")
        time.sleep(3)
        site = next((x["fiyat"] for x in (s or []) if x.get("fonKodu") == kod), None)
        if yeni is None and site is None: yok_iki += 1; d = "ikisinde de yok"
        elif yeni is None: yok_yeni += 1; d = "YENİDE YOK"
        elif site is None: yok_site += 1; d = "sitede yok"
        elif abs(yeni - site) < 1e-9: esit += 1; d = "eşit"
        else: fark += 1; d = "FARK"
        satir.append(f"{kod}/{tip} {gun}: yeni {yeni} · site {site} · {d}")
print("\n".join(satir))
print(f"ÖZET (c): {len(satir)} sorgu · eşit {esit} · FARK {fark} · yalnız yenide yok {yok_yeni} · yalnız sitede yok {yok_site} · ikisinde de yok {yok_iki}")
