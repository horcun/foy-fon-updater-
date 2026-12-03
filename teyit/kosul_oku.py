# Tuna bağımsız teyit T1 (3 Ara 2026): kullanım koşulu sayfalarını ham okur,
# anahtar ifadelerin çevresini basar. SALT OKUMA, hiçbir yere yazmaz.
import re, html, urllib.request, ssl
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept-Language": "en-US,en;q=0.9,tr;q=0.8"}
SAYFALAR = [
 ("gold-api terms", "https://gold-api.com/terms", ["commercial", "mobile app", "redistribut", "attribut", "effective", "prohibit"]),
 ("gold-api ana", "https://gold-api.com/", ["rate limit", "XAU", "XPT", "HG", "BTC"]),
 ("ECB disclaimer", "https://www.ecb.europa.eu/services/disclaimer/html/index.en.html", ["free use", "cited", "source", "free of charge", "sold", "third part"]),
 ("Frankfurter license", "https://frankfurter.dev/license/", ["MIT", "own the rates", "terms of use", "provider"]),
 ("Frankfurter docs", "https://frankfurter.dev/", ["provider", "ECB", "TCMB", "Turkey", "blend", "default"]),
 ("Coinbase market data", "https://www.coinbase.com/legal/market_data", ["redistribut", "display", "third part", "consent"]),
 ("OKX API agreement", "https://www.okx.com/help/okx-api-agreement", ["non-commercial", "personal", "display", "9.4"]),
 ("CoinGecko keyless", "https://docs.coingecko.com/docs/keyless-public-api", ["production", "commercial", "Paid"]),
 ("TCMB kullanim", "https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Bottom+Menu/Kullanim+Kosullari", ["ticari", "yazılı izn", "izin"]),
 ("Yahoo terms", "https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html", ["automated means", "express, prior permission", "commercial"]),
 ("Is Yatirim yasal", "https://www.isyatirim.com.tr/tr-tr/Sayfalar/yasal-uyari.aspx", ["çoğaltılamaz", "dağıtılamaz", "Matriks", "izni"]),
 ("BIST veri SSS", "https://www.borsaistanbul.com/tr/sayfa/2541/veri-dagitim-ve-endeks-lisanslama", ["Dağıtıcı", "lisans", "gecikmeli"]),
]
ctx = ssl.create_default_context()
for ad, url, anahtarlar in SAYFALAR:
    print("=" * 100); print(f"## {ad} — {url}")
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=25, context=ctx) as r:
            ham = r.read().decode("utf-8", "replace"); print(f"HTTP {r.status} son-url {r.geturl()} bayt {len(ham)}")
    except Exception as e:
        print(f"OKUNAMADI: {e!r}"); continue
    metin = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", ham, flags=re.S | re.I)
    metin = html.unescape(re.sub(r"<[^>]+>", " ", metin)); metin = re.sub(r"\s+", " ", metin)
    for m in re.finditer(r"(effective|last updated|son güncelleme|yürürlük)[^.]{0,80}", metin, re.I):
        print("  TARIH:", m.group(0)[:120]); break
    for k in anahtarlar:
        bulunan = [m.start() for m in re.finditer(re.escape(k), metin, re.I)][:2]
        if not bulunan: print(f"  [{k}] YOK"); continue
        for i in bulunan:
            print(f"  [{k}] …{metin[max(0,i-220):i+260]}…")
