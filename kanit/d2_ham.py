"""(d2) Yahoo ham günlük barlar: son 4 bar zaman damgası + kapanış, meta. Salt okuma."""
import json, urllib.request
from datetime import datetime, timedelta, timezone
TR = timezone(timedelta(hours=3))
for h in ["THYAO", "ASELS"]:
    for q in ["interval=1d&range=6mo", "interval=1d&range=10d"]:
        d = json.loads(urllib.request.urlopen(urllib.request.Request(f"https://query1.finance.yahoo.com/v8/finance/chart/{h}.IS?{q}", headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        r = d["chart"]["result"][0]; m = r["meta"]
        ts = r.get("timestamp") or []; cl = r["indicators"]["quote"][0].get("close") or []
        son = [(datetime.fromtimestamp(t, TR).isoformat(), c) for t, c in list(zip(ts, cl))[-4:]]
        print(h, q, "· meta regularMarketTime", datetime.fromtimestamp(m.get("regularMarketTime", 0), TR).isoformat(), m.get("regularMarketPrice"), "· son barlar", son)
