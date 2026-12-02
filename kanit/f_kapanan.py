"""(f2) Kapanmış fonlar: fonFiyatBilgiGetir boş dönen 15 fonun geçmişi toplu uçta (fonKod + aralık) var mı? Salt okuma."""
import json, os, time, urllib.request, urllib.error
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"
KODLAR = ["HNC","GSO","TNR","ZCH","ZKK","HPC","IZV","TNA","ZCF","DMR","GO2","ZNF","GO3","ZSK","ZFZ"]
def post(u, b, ref):
    req = urllib.request.Request(u, data=json.dumps(b).encode(), headers={"User-Agent": UA, "Content-Type": "application/json", "Origin": "https://www.tefas.gov.tr", "Referer": ref})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status, json.loads(r.read()).get("resultList")
    except urllib.error.HTTPError as e: return e.code, None
for k in KODLAR:
    a = json.load(open(f"gecmis/{k}.json"))["daily"]; ilk, son = min(a), max(a)
    for tip in ["YAT", "EMK"]:
        st, L = post("https://www.tefas.gov.tr/api/funds/fonGnlBlgSiraliGetirDosya",
            {"dil":"TR","fonTipi":tip,"fonKod":k,"fonGrup":None,"basTarih":son.replace("-",""),"bitTarih":son.replace("-",""),"fonTurAciklama":None,"fonTurKod":None,"fonUnvanTip":None,"kurucuKod":None,"sfonTurKod":None},
            f"https://www.tefas.gov.tr/tr/fon-verileri?fundType={tip}")
        time.sleep(4)
        if L: break
    print(f"{k}: arşiv {ilk}…{son} ({len(a)} gün) · toplu uç son gün ({tip}): HTTP {st} · {len(L) if L is not None else '-'} satır · {L[0] if L else ''}")
