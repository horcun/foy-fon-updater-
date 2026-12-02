"""(a3) a2 ham verisiyle güncel liste karşılaştırması — ağsız. Eski yol = Gist; yeni yol varyantları:
 V1 = bugün + önceki 3 iş günü (güncelleyici kuralının birebiri), V2 = bugün + yalnız önceki iş günü."""
import json
from datetime import date, timedelta
d = json.load(open("cikti/a2.json"))
print("okuma:", d["okuma"])
def bicim(L): return [[f["fonKodu"], f["fonUnvan"], round(f["fiyat"], 6)] for f in (L or []) if f.get("fiyat") and f["fiyat"] > 0]
def isgunu_farki(a, b):
    a, b = date.fromisoformat(a), date.fromisoformat(b); n = 0
    while a < b:
        a += timedelta(days=1); n += a.weekday() < 5
    return n
for tip, gdosya in [("YAT", "foy-fonlar.json"), ("EMK", "foy-emeklilik.json")]:
    gist = d["gist"][gdosya]
    gunler = sorted({k.split("|")[1] for k in d["liste"] if k.startswith(tip)}, reverse=True)
    bugun = gunler[0]; listeler = {g: bicim(d["liste"][f"{tip}|{g}"]) for g in gunler}
    tarihli = {}
    for g in sorted(gunler):
        for s in listeler[g]: tarihli.setdefault(s[0], {})[g] = s[2]
    def kur(derinlik):
        bugunku = listeler[bugun]; var = {s[0] for s in bugunku}; son = {}; aday = []
        for g in gunler[1:1 + derinlik]:
            for s in listeler[g]:
                son.setdefault(s[0], (g, s[2])); aday.append(s)
        out = list(bugunku)
        for s in aday:
            if s[0] in var: continue
            sf = son.get(s[0])
            if not sf or isgunu_farki(sf[0], bugun) > 3: continue
            out.append([s[0], s[1], sf[1]]); var.add(s[0])
        return out
    def gun_of(k, f): return max([g for g, v in tarihli.get(k, {}).items() if abs(v - f) < 1e-9] or ["?"])
    print(f"\n######## {tip}: bugün={bugun} ({len(listeler[bugun])} fon) · Gist {len(gist)}")
    for ad, yeni in [("V1 (3 iş günü)", kur(3)), ("V2 (1 iş günü)", kur(1))]:
        E = {s[0]: s for s in gist}; Y = {s[0]: s for s in yeni}
        esit = ad_f = 0; taze, eski_taze, acik, yalniz_e, yalniz_y = [], [], [], [], []
        for k, e in E.items():
            y = Y.get(k)
            if not y: yalniz_e.append(f"{k}(Gist fiyat günü {gun_of(k, e[2])})"); continue
            ad_f += y[1] != e[1]
            if abs(y[2] - e[2]) < 1e-9: esit += 1; continue
            gy, ge = gun_of(k, y[2]), gun_of(k, e[2])
            (taze if gy > ge and ge != "?" else eski_taze if ge > gy and gy != "?" else acik).append(f"{k} Gist {e[2]}({ge}) yeni {y[2]}({gy})")
        for k, y in Y.items():
            if k not in E: yalniz_y.append(f"{k}({gun_of(k, y[2])})")
        print(f"--- {ad}: yeni {len(Y)} · fiyat eşit {esit} · ad farkı {ad_f}")
        print(f"  yeni daha taze (Gist sabah koşusundan sonra fiyatlanan): {len(taze)} · örnek {taze[:6]}")
        print(f"  Gist daha taze: {len(eski_taze)} · {eski_taze[:20]}")
        print(f"  açıklanamayan: {len(acik)} · {acik[:20]}")
        print(f"  yalnız Gist'te: {len(yalniz_e)} · {yalniz_e[:30]}")
        print(f"  yalnız yenide: {len(yalniz_y)} · {yalniz_y[:30]}")
    # Gist'in hangi günün listesi olduğu
    for g in gunler[1:3]:
        L = {s[0]: s[2] for s in listeler[g]}
        print(f"  Gist fiyatlarının {g} listesiyle eşitliği: {sum(1 for s in gist if s[0] in L and abs(L[s[0]] - s[2]) < 1e-9)}/{len(gist)}")
