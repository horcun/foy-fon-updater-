"""2. tur: kapsam + eksik koşul sayfaları (salt okuma). 3 Ara 2026."""
import re, html, json, urllib.request, urllib.error
UA={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36","Accept-Language":"tr,en;q=0.8"}
def al(u):
    try: r=urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=30); return r.status,r.read()
    except urllib.error.HTTPError as e: return e.code,b''
    except Exception as e: return 0,str(e).encode()
def tx(b):
    t=b.decode('utf-8','replace'); t=re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>',' ',t); t=re.sub(r'<[^>]+>',' ',t); return re.sub(r'\s+',' ',html.unescape(t))
def ara(ad,u,kw,n=5):
    s,b=al(u); t=tx(b); print(f"\n##### {ad} · {u} · HTTP {s} · {len(t)}")
    m=re.search(r'(?i)(last (updated|revised|modified)|son güncelleme|effective date|Latest Version)[^.]{0,60}',t)
    if m: print("  TARİH:",m.group(0)[:100])
    son=-999;k=0
    for x in re.finditer(kw,t,re.I):
        if x.start()-son<350: continue
        son=x.start(); print("  »",t[max(0,x.start()-220):x.start()+280]); k+=1
        if k>=n: break
# Frankfurter kapsam
s,b=al("https://api.frankfurter.dev/v2/providers"); print("##### frankfurter providers",s)
try:
    j=json.loads(b); L=j if isinstance(j,list) else j.get('providers',j)
    for p in L:
        sp=json.dumps(p,ensure_ascii=False)
        if re.search(r'(?i)turk|tcmb|ecb|cbrt',sp): print("  ",sp[:600])
    print("  sağlayıcı sayısı",len(L))
except Exception as e: print(" ",b[:300],e)
for u in ["https://api.frankfurter.dev/v2/rates?base=USD&quotes=TRY,KWD,QAR,SAR,AED,RUB,CNY,EUR","https://api.frankfurter.dev/v2/rates?base=TRY&quotes=USD,KWD,QAR,SAR,AED,RUB,CNY"]:
    s,b=al(u); print("  ",u,s,b[:900].decode('utf-8','replace'))
ara("Frankfurter license/terms","https://frankfurter.dev/license/",r"commercial|license|free|attribution|terms|source")
ara("Frankfurter methodology","https://frankfurter.dev/methodology/",r"blend|provider|TCMB|Turkey|median|source")
# gold-api kapsam
ara("gold-api assets","https://gold-api.com/assets",r"XAU|XAG|XPT|XPD|HG|oil|brent|gas|wheat|corn|alumin",8)
ara("gold-api docs","https://gold-api.com/docs",r"symbol|rate limit|history|free|attribution",6)
s,b=al("https://api.gold-api.com/symbols"); print("##### gold-api /symbols",s,b[:1500].decode('utf-8','replace'))
# TCMB koşullar
for u in ["https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Bottom+Menu/Kullanim+Sartlari","https://www.tcmb.gov.tr/wps/wcm/connect/tr/tcmb+tr/bottom+menu/kullanim+sartlari","https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Bottom+Menu/Yasal+Uyari"]:
    ara("TCMB",u,r"ticari|yazılı izn|kaynak gösteri",4)
s,b=al("https://www.tcmb.gov.tr/"); t=b.decode('utf-8','replace'); print("  TCMB ana link adayları:",sorted(set(re.findall(r'href="([^"]*(?:Kullan|Yasal|Uyari|uyari|kullan)[^"]*)"',t)))[:10])
ara("EVDS koşul","https://evds3.tcmb.gov.tr/",r"kullanım koşul|ticari|kaynak göster",3)
# Kraken / Binance / OKX / Bitstamp
ara("Kraken ToS","https://www.kraken.com/legal/terms",r"market data|redistribut|scrap|automated|commercial",5)
ara("Kraken API docs ToS","https://docs.kraken.com/api/docs/guides/global-intro/",r"terms|market data|redistribut|commercial|rate limit",4)
ara("Binance ToU","https://www.binance.com/en/terms",r"market data|redistribut|commercial",4)
ara("Binance API ToU","https://developers.binance.com/docs/binance-spot-api-docs/faqs/market_data_only",r"commercial|terms|redistribut|public market data",4)
ara("OKX API agreement","https://www.okx.com/help/okx-api-agreement",r"market data|redistribut|commercial|display",5)
ara("Bitstamp market data","https://www.bitstamp.net/market-data-policy/",r"market data|redistribut|commercial|display",4)
ara("BtcTurk kullanım","https://www.btcturk.com/kullanim-sozlesmesi",r"API|piyasa verisi|ticari|çoğalt",4)
# TEFAS (tarayıcı başlığı ile) ve İş Yatırım
for u in ["https://www.tefas.gov.tr/YasalUyari.aspx","https://www.tefas.gov.tr/KullanimKosullari.aspx","https://www.takasbank.com.tr/tr/yasal-uyari"]:
    ara("TEFAS/Takasbank",u,r"ticari|çoğalt|izin|kopya|kaynak gösteri|yayımla|kullanıl",4)
for u in ["https://www.isyatirim.com.tr/tr-tr/Sayfalar/Yasal-Uyari.aspx","https://www.isyatirim.com.tr/tr-tr/Sayfalar/KullanimKosullari.aspx","https://www.isyatirim.com.tr/tr-tr/analiz/Sayfalar/default.aspx"]:
    ara("İş Yatırım",u,r"çoğalt|ticari|izin|dağıtıl|yayımla",3)
ara("BIST veri yayın ürünleri","https://www.borsaistanbul.com/veriler/veri-yayini/veri-yayin-urunleri",r"gecikmeli|15 dakika|internet|ücretsiz|ücret",5)
ara("BIST veri ücretleri","https://www.borsaistanbul.com/veriler/veri-yayini/veri-yayin-ucretleri",r"gecikmeli|internet|mobil|ücretsiz|TL|USD",6)
