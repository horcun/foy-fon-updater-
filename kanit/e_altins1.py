"""(e) ALTINS1 geçmişi için İş Yatırım uçları — arşivle karşılaştırma. Salt okuma."""
import json, time, urllib.request
A = json.load(open("gecmis/ALTINS1.json"))["daily"]
print(f"arşiv: {len(A)} gün · {min(A)}…{max(A)}")
UA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
B = "https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/"
denemeler = [
  ("ChartData E.BIST", B + "ChartData.aspx/IndexHistoricalAll?period=1440&from=20261001000000&to=20261203235959&endeks=ALTINS1.E.BIST"),
  ("ChartData yalın", B + "ChartData.aspx/IndexHistoricalAll?period=1440&from=20261001000000&to=20261203235959&endeks=ALTINS1"),
  ("ChartData S.BIST", B + "ChartData.aspx/IndexHistoricalAll?period=1440&from=20261001000000&to=20261203235959&endeks=ALTINS1.S.BIST"),
  ("ChartData ASELS (kontrol)", B + "ChartData.aspx/IndexHistoricalAll?period=1440&from=20261101000000&to=20261203235959&endeks=ASELS.E.BIST"),
  ("HisseTekil ALTIN", B + "Data.aspx/HisseTekil?hisse=ALTIN&startdate=01-10-2026&enddate=03-12-2026"),
  ("HisseTekil ASELS (kontrol)", B + "Data.aspx/HisseTekil?hisse=ASELS&startdate=25-11-2026&enddate=03-12-2026"),
]
for ad, u in denemeler:
    time.sleep(1)
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30); b = r.read()
        print(f"{ad}: HTTP {r.status} · {len(b)} B · {b[:300]!r}")
        d = json.loads(b)
        seri = d.get("data") if isinstance(d, dict) else None
        if seri and "ALTINS1" in u:
            from datetime import datetime, timedelta, timezone
            TR = timezone(timedelta(hours=3)); es = fk = 0; ornek = []
            for ms, v in seri:
                g = datetime.fromtimestamp(ms / 1000, TR).strftime("%Y-%m-%d")
                if g in A:
                    if abs(v - A[g]) < 1e-9: es += 1
                    else: fk += 1; ornek.append(f"{g} İş {v} arşiv {A[g]}")
            print(f"   arşivle: {len(seri)} nokta · eşit {es} · fark {fk} · {' | '.join(ornek[:15])}")
    except Exception as e:
        print(f"{ad}: HATA {e}")
