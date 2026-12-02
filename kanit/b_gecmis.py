"""(b) Grafik noktaları: eski arşiv (gecmis/<KOD>.json) ↔ yeni yol (fonFiyatBilgiGetir, periyod 6).
Kullanım: python3 kanit/b_gecmis.py <parça> <parça_sayısı>. Salt okuma."""
import json, os, sys, time, urllib.request, urllib.error
parca, toplam = int(sys.argv[1]), int(sys.argv[2])
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"
def gecmis(kod, p=6):
    for deneme in range(4):
        req = urllib.request.Request("https://www.tefas.gov.tr/api/funds/fonFiyatBilgiGetir",
            data=json.dumps({"fonKodu": kod, "dil": "TR", "periyod": p}).encode(),
            headers={"User-Agent": UA, "Content-Type": "application/json", "Origin": "https://www.tefas.gov.tr",
                     "Referer": f"https://www.tefas.gov.tr/tr/fon-detayli-analiz?fonKod={kod}"})
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                return 200, {x["tarih"][:10]: x["fiyat"] for x in (json.loads(r.read()).get("resultList") or []) if x.get("fiyat")}
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(30 * (deneme + 1)); continue
            return e.code, None
        except Exception:
            time.sleep(5); continue
    return 429, None
kodlar = sorted(f[:-5] for f in os.listdir("gecmis") if f.endswith(".json") and f != "ALTINS1.json")
benim = kodlar[parca::toplam]
oz = {"fon": 0, "tam_esit": 0, "nokta": 0, "nokta_esit": 0, "nokta_fark": 0, "nokta_tefaste_yok": 0,
      "tefas_bos_fon": 0, "hata_fon": 0, "bosluk_dolduran": 0, "arsiv_oncesi_nokta": 0, "istek_429_sonrasi": 0}
ornek = {"fark": [], "tefaste_yok": [], "tefas_bos": [], "hata": []}
t0 = time.time()
for kod in benim:
    arsiv = {g: v for g, v in (json.load(open(f"gecmis/{kod}.json")).get("daily") or {}).items() if isinstance(v, (int, float)) and v > 0}
    if not arsiv: continue
    oz["fon"] += 1
    st, t = gecmis(kod)
    time.sleep(0.4)
    if t is None:
        oz["hata_fon"] += 1; ornek["hata"].append(f"{kod}:{st}"); continue
    if not t:
        oz["tefas_bos_fon"] += 1; ornek["tefas_bos"].append(f"{kod}(arşiv son {max(arsiv)})"); continue
    bas, son = min(arsiv), max(arsiv)
    esit = True
    for g, v in arsiv.items():
        oz["nokta"] += 1
        if g not in t:
            if g >= min(t):   # TEFAS penceresi içinde ama o gün yok
                oz["nokta_tefaste_yok"] += 1; esit = False
                if len(ornek["tefaste_yok"]) < 40: ornek["tefaste_yok"].append(f"{kod} {g}")
            else:
                oz["nokta"] -= 1   # periyod 6 penceresinin dışında (6 aydan eski) — karşılaştırılamaz
            continue
        if abs(round(t[g], 6) - v) < 1e-9: oz["nokta_esit"] += 1
        else:
            oz["nokta_fark"] += 1; esit = False
            if len(ornek["fark"]) < 40: ornek["fark"].append(f"{kod} {g} arşiv {v} TEFAS {t[g]}")
    oz["bosluk_dolduran"] += sum(1 for g in t if bas <= g <= son and g not in arsiv)
    oz["arsiv_oncesi_nokta"] += sum(1 for g in t if g < bas)
    oz["tam_esit"] += 1 if esit else 0
oz["sure_sn"] = round(time.time() - t0)
print("ÖZET", json.dumps(oz, ensure_ascii=False))
for k, v in ornek.items(): print(f"ÖRNEK {k} ({len(v)}): {' | '.join(v[:40])}")
