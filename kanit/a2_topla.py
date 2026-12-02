"""(a2) Ham veri toplama: Gist (iki dosya) + TEFAS listeleri (bugün + 4 iş günü, YAT/EMK) + 3 günlük
aralık sorgusu. İstekler arası 12 sn (TEFAS liste ucu ~6 hızlı istekte 429). Çıktı: artifact. Salt okuma."""
import json, time, urllib.request, urllib.error, os
from datetime import datetime, timedelta, timezone
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"
TR = timezone(timedelta(hours=3))
def liste(tip, bas, bit):
    b = {"dil":"TR","fonTipi":tip,"fonKod":None,"fonGrup":None,"basTarih":bas,"bitTarih":bit,"fonTurAciklama":None,"fonTurKod":None,"fonUnvanTip":None,"kurucuKod":None,"sfonTurKod":None}
    req = urllib.request.Request("https://www.tefas.gov.tr/api/funds/fonGnlBlgSiraliGetirDosya", data=json.dumps(b).encode(),
        headers={"User-Agent": UA, "Content-Type": "application/json", "Origin": "https://www.tefas.gov.tr", "Referer": f"https://www.tefas.gov.tr/tr/fon-verileri?fundType={tip}"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=40) as r: raw = r.read(); return r.status, raw, time.time() - t
    except urllib.error.HTTPError as e: return e.code, e.read(), time.time() - t
G = "https://gist.githubusercontent.com/horcun/a507936dc7a68ae1f9e49c5e4c7e2190/raw/"
out = {"okuma": datetime.now(timezone.utc).isoformat(), "gist": {}, "liste": {}, "aralik": {}}
for f in ["foy-fonlar.json", "foy-emeklilik.json"]:
    out["gist"][f] = json.loads(urllib.request.urlopen(G + f + "?t=" + str(time.time()), timeout=20).read())
g = datetime.now(TR).date(); gunler = [g]
while len(gunler) < 5:
    g -= timedelta(days=1)
    if g.weekday() < 5: gunler.append(g)
for tip in ["YAT", "EMK"]:
    for d in gunler:
        k = d.strftime("%Y%m%d"); st, raw, s = liste(tip, k, k)
        L = json.loads(raw).get("resultList") if st == 200 else None
        out["liste"][f"{tip}|{d.isoformat()}"] = L
        print(f"{tip} {d}: HTTP {st} · {s:.1f} sn · {len(raw)} B · {len(L) if L is not None else '-'} satır", flush=True)
        time.sleep(12)
bas, bit = gunler[3].strftime("%Y%m%d"), gunler[1].strftime("%Y%m%d")
for tip in ["YAT", "EMK"]:
    st, raw, s = liste(tip, bas, bit)
    L = json.loads(raw).get("resultList") if st == 200 else None
    out["aralik"][tip] = L
    print(f"ARALIK {tip} {bas}-{bit}: HTTP {st} · {s:.1f} sn · {len(raw)} B · {len(L) if L is not None else '-'} satır · tarihler {sorted({x['tarih'] for x in L}) if L else '-'}", flush=True)
    time.sleep(12)
print("429 dayanıklılığı: 8 liste isteği 1,5 sn aralıkla (bugün YAT)")
d = []
for i in range(8):
    st, raw, s = liste("YAT", gunler[1].strftime("%Y%m%d"), gunler[1].strftime("%Y%m%d")); d.append(st); time.sleep(1.5)
print("  durumlar:", d)
if 429 in d:
    for bek in [15, 30, 60, 120]:
        time.sleep(bek); st = liste("YAT", gunler[1].strftime("%Y%m%d"), gunler[1].strftime("%Y%m%d"))[0]
        print(f"  +{bek} sn: {st}", flush=True)
        if st == 200: break
os.makedirs("cikti", exist_ok=True)
json.dump(out, open("cikti/a2.json", "w"), ensure_ascii=False)
