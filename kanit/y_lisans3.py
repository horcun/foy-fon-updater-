"""3. tur: TCMB koşul, OKX §9, BIST gecikmeli veri, TEFAS (salt okuma). 3 Ara 2026."""
import re, html, urllib.request, urllib.error, http.cookiejar
cj=http.cookiejar.CookieJar(); op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
UA={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36","Accept":"text/html,application/xhtml+xml","Accept-Language":"tr-TR,tr;q=0.9,en;q=0.8"}
def tx(u):
    try: r=op.open(urllib.request.Request(u,headers=UA),timeout=30); b=r.read(); s=r.status
    except urllib.error.HTTPError as e: return e.code,''
    except Exception as e: return 0,str(e)
    t=b.decode('utf-8','replace'); t=re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>',' ',t); t=re.sub(r'<[^>]+>',' ',t); return s,re.sub(r'\s+',' ',html.unescape(t))
def ara(ad,u,kw,n=5,w=300):
    s,t=tx(u); print(f"\n##### {ad} · {u} · HTTP {s} · {len(t)}")
    if len(t)<200: print("  ham:",t[:200])
    son=-999;k=0
    for x in re.finditer(kw,t,re.I):
        if x.start()-son<350: continue
        son=x.start(); print("  »",t[max(0,x.start()-200):x.start()+w]); k+=1
        if k>=n: break
tx("https://www.tcmb.gov.tr/")
for u in ["https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Bottom+Menu/Diger/Kullanim+Sartlari","https://www.tcmb.gov.tr/wps/wcm/connect/EN/TCMB+EN/Bottom+Menu/Other/Disclaimer","https://www.tcmb.gov.tr/wps/wcm/connect/EN/TCMB+EN/Bottom+Menu/Other/Terms+of+Use"]:
    ara("TCMB",u,r"ticari|yazılı izn|kaynak gösteri|commercial|written permission|source",4)
s,t=tx("https://www.okx.com/help/okx-api-agreement"); i=t.find("9. "); 
for m in re.finditer(r"9\.\d? ?[A-Z][^.]{0,40}(Market Data|Data)",t): print("\n##### OKX §9 başlık:",t[m.start():m.start()+1800]); break
for m in re.finditer(r"(?i)(redistribut|display)[^.]{0,200}Market Data|Market Data[^.]{0,200}(redistribut|commercial|display)",t):
    print("  OKX »",t[max(0,m.start()-150):m.end()+200])
ara("BIST veri dağıtım sözleşmesi","https://www.borsaistanbul.com/veriler/veri-yayini/borsa-istanbul-veri-dagitim-sozlesmesi",r"gecikmeli|internet|ücret|alt dağıtıcı",6)
ara("BIST alt dağıtıcı","https://www.borsaistanbul.com/veriler/veri-yayini/veri-dagitici-kuruluslar",r"alt dağıtıcı|gecikmeli|ücret",4)
for u in ["https://www.tefas.gov.tr/","https://www.tefas.gov.tr/YasalUyari.aspx"]:
    ara("TEFAS",u,r"ticari|çoğalt|izin|kaynak gösteri|yayımla|kullanılam",4)
ara("Takasbank yasal","https://www.takasbank.com.tr/tr/yasal-uyari",r"ticari|çoğalt|izin|kaynak gösteri|yayımla",4)
ara("Kraken legal (EN)","https://www.kraken.com/en-us/legal",r"market data|API|redistribut",4)
