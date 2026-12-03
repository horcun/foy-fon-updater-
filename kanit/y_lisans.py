"""Kullanım koşulu sayfalarını birincil kaynaktan oku (salt okuma) — anahtar kelime çevresi. 3 Ara 2026."""
import re, html, urllib.request, urllib.error, sys, io
UA={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36","Accept-Language":"tr,en;q=0.8"}
def metin(u):
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=30); b=r.read()
        if u.endswith('.pdf') or b[:4]==b'%PDF':
            try:
                import subprocess; open('/tmp/x.pdf','wb').write(b); t=subprocess.run(['pdftotext','-layout','/tmp/x.pdf','-'],capture_output=True,text=True).stdout
            except Exception as e: t='PDF:'+str(e)
            return r.status,t
        t=b.decode('utf-8','replace'); t=re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>',' ',t); t=re.sub(r'<[^>]+>',' ',t); t=html.unescape(t); return r.status,re.sub(r'\s+',' ',t)
    except urllib.error.HTTPError as e: return e.code,''
    except Exception as e: return 0,str(e)[:100]
SAY=[
("TCMB kullanım şartları","https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Main+Menu/Diger/Kullanim+Sartlari",r"ticari|izn|kaynak göster"),
("TCMB EVDS koşul","https://evds3.tcmb.gov.tr/igmevdsms-dis/kullanimKosullari",r"ticari|kaynak|üçüncü"),
("ExchangeRate-API free","https://www.exchangerate-api.com/docs/free",r"commercial|redistribut|attribution|rate limit|429"),
("ExchangeRate-API terms","https://www.exchangerate-api.com/terms",r"commercial|redistribut|resell|display"),
("Frankfurter","https://frankfurter.dev/",r"commercial|license|free|limit|ECB|source"),
("ECB reuse","https://www.ecb.europa.eu/services/disclaimer/html/index.en.html",r"reproduc|commercial|source is acknowledged|free of charge"),
("ECB kurlar","https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html",r"information purposes|TRY|Turkish"),
("CoinGecko api terms","https://www.coingecko.com/en/api_terms",r"commercial|attribution|redistribut|display|Demo|Public API"),
("CoinGecko keyless","https://docs.coingecko.com/docs/keyless-public-api",r"attribution|commercial|rate|keyless|display"),
("Coinbase market data","https://www.coinbase.com/legal/market_data",r"redistribut|display|commercial|non-commercial|internal"),
("Kraken terms","https://www.kraken.com/legal",r"market data|API|redistribut|commercial use"),
("Kraken API terms","https://www.kraken.com/legal/api-terms",r"market data|redistribut|commercial|display"),
("Bitstamp terms","https://www.bitstamp.net/terms-of-use/",r"market data|API|redistribut|commercial"),
("Binance terms","https://www.binance.com/en/terms",r"market data|redistribut|commercial|crawl|scrap|API"),
("Binance Vision ToU","https://data.binance.vision/Binance_Vision-Terms_of_Use.pdf",r"commercial|academic|redistribut|display"),
("gold-api.com","https://gold-api.com/",r"free|commercial|limit|license|terms|attribution"),
("gold-api terms","https://gold-api.com/terms",r"commercial|redistribut|license|attribution"),
("Yahoo ToS","https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html",r"automated|scrap|crawl|commercial"),
("Yahoo Finance ek","https://legal.yahoo.com/us/en/yahoo/terms/product-atos/finance/index.html",r"redistribut|commercial|data|personal"),
("TEFAS koşul","https://www.tefas.gov.tr/YasalUyari.aspx",r"ticari|çoğalt|izin|kopya|kaynak|kullan"),
("TEFAS ana","https://www.tefas.gov.tr/",r"Yasal|Kullanım|Uyarı"),
("İş Yatırım yasal","https://www.isyatirim.com.tr/tr-tr/Sayfalar/yasal-uyari.aspx",r"çoğalt|ticari|izin|dağıt|kopya"),
("BIST veri SSS","https://borsaistanbul.com/sss/veri-dagitim-ve-endeks-lisanslama",r"gecikmeli|ücret|lisans|alt dağıtıcı|internet"),
("BIST veri yayını","https://www.borsaistanbul.com/veriler/veri-yayini",r"gecikmeli|ücret|lisans|15 dakika|alt"),
("fawazahmed0 LICENSE","https://raw.githubusercontent.com/fawazahmed0/exchange-api/main/LICENSE",r"CC0|Public Domain|commercial"),
("fawazahmed0 README","https://raw.githubusercontent.com/fawazahmed0/exchange-api/main/README.md",r"source|License|free|limit|fallback"),
]
for ad,u,kw in SAY:
    s,t=metin(u); print(f"\n##### {ad} · {u} · HTTP {s} · {len(t)} karakter")
    m=re.search(r'(?i)(last (updated|revised|modified)|son güncelleme|effective date|Latest Version)[^.]{0,60}',t)
    if m: print("  TARİH:",m.group(0)[:100])
    n=0; son=-999
    for x in re.finditer(kw,t,re.I):
        if x.start()-son<350: continue
        son=x.start(); print("  »",t[max(0,x.start()-220):x.start()+260].strip()); n+=1
        if n>=6: break
