"""Canlı fiyat sağlık nöbetçisi (Orçun, 3 Ara 2026: "50 ücretli abone … canlı fiyat gösteriminde bir
aksama var mı testini günde bir kere"; tasarım: kule ajanda/genel_mudur--canli-fiyat-saglik-kontrolu).

Ne yapar: FÖY uygulamasının KENDİ fiyat uçlarını (FinansalOzgurluk services/prices.js,
kapanisUzlasi.js, tefasDogrudan.js, fonListesi.js) temsilci sembollerle sorgular ve her biri için üç şeye bakar:
fiyat geldi mi · fiyatın yaşı (seans açıkken <= 30 dk) · günlük değişim makul mü (|%| < 15).
ABD için ayrıca (24 Ara 2026): günlük değişim GÖSTERİLEBİLİR mi — uygulamanın önceki kapanış yolu taklit
edilir, günü takvimdeki beklenen seans mı bakılır; 1.8.3 ve PR #928 ayrı yazılır, gizliyse kırmızı.
Bütün türlerde ayrıca (31 Ara 2026): günlük değişimin REFERANSI bulunabiliyor mu — emtia/döviz 5 dk ve 1g serisi,
kripto 00:00 mumu, BIST önceki kapanış, fon önceki gün listesi. 31 Ara'da Yahoo emtia 5 dk serisini 200 ile BOŞ verdi,
fiyat geldiği için nöbetçi yeşil kaldı ama ekranda değişim yoktu. Boş seri kırmızıdır.
Günde iki koşu (Orçun, 3 Ara: "günde 2 kez, ilk kontrol 11:15"): sabah 08:15Z (ABD kapalı beklenir; TEFAS bugünkü liste yoksa önceki gün kabul) ve akşam 14:45Z.
Yapay zekâ oturumu YOK, gizli anahtar gerekmez, Telegram yok (Orçun, 3 Ara: "Kuleden bakarım"): sonuç yalnız kuleye düşer. Hiçbir yere fiyat yazmaz.

Sınıflar: BIST (THYAO, ASELS) · ABD hisse+ETF (AAPL, VOO) · döviz (USDTRY, EURTRY) · altın/gümüş
(GC=F, SI=F + gold-api XAU/XAG) · emtia (CL=F) · ALTINS1 (İş Yatırım) · kripto (Binance iki uç, BTC/ETH) ·
fon (Gist tazeliği + TEFAS önceki iş günü listesi) · yedekler (gold-api BTC, ECB eurofxref).
Cumartesi yalnız kripto + fon (piyasalar kapalı); Pazar koşmaz (zamanlayıcı da Pzt-Cmt).

Koşum: python canli_fiyat.py [--cikti sonuc.json] [--tur hafta_ici|cumartesi]
Kurallar (ağsız): python -m unittest test_canli_fiyat
Çıkış: 0 hepsi yeşil · 1 en az bir kırmızı.

⚠️ Binance isteklerine `_=${Date.now()}` GİBİ parametre EKLENMEZ (Binance -1104 ile reddeder; FÖY CLAUDE.md §4).
   Yahoo isteklerinde uygulama gibi `_=` korunur (Yahoo yok sayar).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

ESIK_YAS_DK = 30          # seans açıkken fiyatın en çok yaşı
ESIK_DEGISIM = 0.15       # günlük değişim |%| üst sınırı
GIST_ID = "a507936dc7a68ae1f9e49c5e4c7e2190"     # foy-fon-updater- Gist'i (update_fon.py ile aynı)
GIST_YAT_DOSYA = "foy-fonlar.json"
# Gist önce git ile okunur (anahtarsız; içerik + son yazım zamanı), olmazsa raw adresten (içerik var, zaman yok).
# api.github.com KULLANILMAZ: kimliksiz sınır IP başına 60/saat, Actions IP'si paylaşılır → ara ara 403 (30 Ara 2026);
# koşunun GITHUB_TOKEN'ı da Gist ucunda "Resource not accessible by integration" 403'ü alıyor (koşu 77, ölçüldü).
GIST_GIT = f"https://gist.github.com/{GIST_ID}.git"
GIST_RAW = f"https://gist.githubusercontent.com/horcun/{GIST_ID}/raw/{GIST_YAT_DOSYA}"
ZAMAN_ASIMI = 20
TEFAS_LISTE = "https://www.tefas.gov.tr/api/funds/fonGnlBlgSiraliGetirDosya"
UA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
TESHIS_BASLIKLARI = ("x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-used", "x-ratelimit-reset",
                     "x-ratelimit-resource", "retry-after", "x-github-request-id")

YAHOO = [   # (sınıf, sembol, ad)
    ("BIST", "THYAO.IS", "THYAO"), ("BIST", "ASELS.IS", "ASELS"),
    ("ABD", "AAPL", "AAPL"), ("ABD", "VOO", "VOO (ETF)"),
    ("DOVIZ", "USDTRY=X", "USD/TRY"), ("DOVIZ", "EURTRY=X", "EUR/TRY"),
    ("ALTIN", "GC=F", "Altın vadeli (GC=F)"), ("GUMUS", "SI=F", "Gümüş vadeli (SI=F)"),
    ("EMTIA", "CL=F", "Petrol (CL=F)"),
]
GOLD_API = [("ALTIN", "XAU", "Altın spot (gold-api)"), ("GUMUS", "XAG", "Gümüş spot (gold-api)")]
BINANCE = ["https://api.binance.com", "https://data-api.binance.vision"]

# ABD "günlük değişim gösterilebilir mi" (Orçun 24 Ara: "en ufak aksama … direkt abone kaybına yol açar").
ABD_DEGISIM = [("AAPL", "AAPL"), ("VOO", "VOO (ETF)"), ("META", "META"), ("GOOG", "GOOG")]
# Uygulamanın takvimi: FinansalOzgurluk services/marketPolicy.js US_EQUITY_HOLIDAYS ile BİREBİR (yıl yoksa "bilinmiyor").
# Erken kapanış ayrı tabloda (ABD_ERKEN); `abd_seans` 1.8.3/1.8.4 davranışını taklit ettiği için onu KULLANMAZ.
ABD_TATIL = {
    2026: {"2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03",
           "2026-09-07", "2026-11-26", "2026-12-25"},
    2027: {"2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05",
           "2027-09-06", "2027-11-25", "2027-12-24"},
}

# Günlük değişim referansı (31 Ara 2026): uygulamada TR 00:00 fiyatından ölçülen sınıflar.
GECE_REFERANSI = [
    ("DOVIZ", "USDTRY=X", "USD/TRY"), ("DOVIZ", "EURTRY=X", "EUR/TRY"),
    ("ALTIN", "GC=F", "Altın vadeli"), ("GUMUS", "SI=F", "Gümüş vadeli"),
    ("EMTIA", "CL=F", "Petrol"), ("EMTIA", "HG=F", "Bakır"), ("EMTIA", "NG=F", "Doğalgaz"),
]
BIST_DEGISIM = [("THYAO.IS", "THYAO"), ("ASELS.IS", "ASELS")]
# Borsa İstanbul tam tatilleri (uygulamanın takvimiyle aynı günler; yıl yoksa "bilinmiyor").
BIST_TATIL = {
    2026: {"2026-01-01", "2026-03-20", "2026-03-21", "2026-03-22", "2026-04-23", "2026-05-01", "2026-05-19",
           "2026-05-27", "2026-05-28", "2026-05-29", "2026-05-30", "2026-07-15", "2026-08-30", "2026-10-29"},
    2027: {"2027-01-01", "2027-03-09", "2027-03-10", "2027-03-11", "2027-04-23", "2027-05-01", "2027-05-16",
           "2027-05-17", "2027-05-18", "2027-05-19", "2027-07-15", "2027-08-30", "2027-10-29"},
}
# Yarım günler ve CME tam kapanışları (1 Oca 2027: tatilde fiyat akmayınca nöbetçi boşuna kırmızı verdi). Günler uygulamanın
# takvimiyle aynıdır (services/marketPolicy.js); değer, yerel eksende kapanış dakikası. TEFAS, BIST takvimine uyar.
BIST_ERKEN = {"2026-03-19": 760, "2026-05-26": 760, "2026-10-28": 760, "2027-03-08": 760, "2027-10-28": 760}   # TR
ABD_ERKEN = {"2026-11-27": 780, "2026-12-24": 780, "2027-11-26": 780}                                         # ET
CME_TATIL = {2026: {"2026-01-01", "2026-04-03", "2026-12-25"}, 2027: {"2027-01-01", "2027-03-26", "2027-12-25"}}
CME_ERKEN = {"2026-01-19": 870, "2026-02-16": 870, "2026-05-25": 870, "2026-06-19": 780, "2026-07-03": 780, "2026-09-07": 870,
             "2026-11-26": 870, "2027-01-18": 870, "2027-02-15": 870, "2027-05-31": 870, "2027-06-18": 780, "2027-07-05": 780,
             "2027-09-06": 870, "2027-11-25": 870, "2027-12-24": 780}                                          # ET
# Dövizin uygulamada tatil takvimi YOK; burada yalnız dünya çapında kapalı iki gün tanınır (ay-gün).
DOVIZ_TATIL = {"01-01", "12-25"}
# Tatil, donmuş kaynağı örtmesin: tatilde bile son fiyat bundan eskiyse kırmızı (en uzun aradan, bayram + hafta sonundan, uzun).
TATIL_EN_COK_SA = 7 * 24


# ── Saf kurallar (ağsız, test edilir) ─────────────────────────────────────
def sonuc(sinif, ad, durum, aciklama):
    """durum: 'ok' | 'kirmizi' | 'atla'."""
    return {"sinif": sinif, "ad": ad, "durum": durum, "aciklama": aciklama}


def dk_yazi(sn):
    sn = max(0, int(sn))
    if sn < 90:
        return f"{sn} sn"
    if sn < 5400:
        return f"{round(sn / 60)} dk"
    return f"{sn / 3600:.1f} sa"


def piyasa_takvimi(sinif, simdi_sn):
    """Takvime göre piyasa → (durum, neden). durum: 'acik' | 'tatil' | 'yarim' (yarım günün kapanışı geçti) | 'kapali' | 'bilinmiyor'.
    'acik' yalnız fiyatın kesin akması gereken saatlerde döner: açılışın ilk 46 dakikası (15 dk kaynak gecikmesi + yaş eşiği)
    'kapali' sayılır, orada karar Yahoo'nun kendi seans bilgisine kalır."""
    ms = simdi_sn * 1000
    if sinif in ("BIST", "ABD"):
        d, tatil, erken, bas, bit = ((duvar(ms, 3), BIST_TATIL, BIST_ERKEN, 600, 1080) if sinif == "BIST"
                                     else (et(ms), ABD_TATIL, ABD_ERKEN, 570, 960))
        if d["hg"] in (0, 6):
            return "kapali", "hafta sonu"
        if d["yil"] not in tatil:
            return "bilinmiyor", f"{d['yil']} takvimi yok"
        if d["gun"] in tatil[d["yil"]]:
            return "tatil", d["gun"]
        son = erken.get(d["gun"], bit)
        if d["dk"] >= son:
            return ("yarim", d["gun"]) if son < bit else ("kapali", "seans bitti")
        return ("acik", d["gun"]) if d["dk"] >= bas + 46 else ("kapali", "seans yeni ya da başlamadı")
    if sinif not in ("DOVIZ", "ALTIN", "GUMUS", "EMTIA"):
        return "bilinmiyor", "takvimsiz"
    # Küresel piyasalar: işlem günü New York akşamı başlar (CME 18:00 ET, döviz 17:00 ET) ve ertesi günün adını taşır.
    e, doviz = et(ms), sinif == "DOVIZ"
    i = et(ms + (7 if doviz else 6) * 3600 * 1000)
    if i["hg"] in (0, 6):
        return "kapali", "hafta sonu"
    if doviz:
        return ("tatil", i["gun"]) if i["gun"][5:] in DOVIZ_TATIL else ("acik", i["gun"])
    if i["yil"] not in CME_TATIL:
        return "bilinmiyor", f"{i['yil']} takvimi yok"
    if i["gun"] in CME_TATIL[i["yil"]]:
        return "tatil", i["gun"]
    if CME_ERKEN.get(e["gun"], 1440) <= e["dk"] < 1080:
        return "yarim", e["gun"]
    return ("kapali", "günlük ara") if 1020 <= e["dk"] < 1080 + 46 else ("acik", i["gun"])


def beklenen_kapanis(sinif, simdi_sn):
    """Tatil ya da yarım gün yüzünden piyasa kapalıysa açıklama metni, değilse None."""
    durum, gun = piyasa_takvimi(sinif, simdi_sn)
    return {"tatil": f"beklenen kapanış (tatil {gun})", "yarim": f"beklenen kapanış (yarım gün {gun})"}.get(durum)


def yahoo_degerlendir(sinif, ad, meta, simdi_sn):
    """Yahoo chart v8 `meta` (uygulama 1d/1d uçları): fiyat + yaş + değişim. Tatil/yarım günde eski fiyat beklenen
    kapanıştır; takvime göre piyasa açıksa Yahoo "kapalı" dese de eski fiyat kırmızıdır."""
    meta = meta if isinstance(meta, dict) else {}
    fiyat = meta.get("regularMarketPrice")
    if not isinstance(fiyat, (int, float)) or isinstance(fiyat, bool) or fiyat <= 0:
        return sonuc(sinif, ad, "kirmizi", "fiyat gelmedi")
    onceki = meta.get("chartPreviousClose") or meta.get("previousClose")
    degisim = None
    if isinstance(onceki, (int, float)) and onceki > 0:
        degisim = fiyat / onceki - 1
        if abs(degisim) >= ESIK_DEGISIM:
            return sonuc(sinif, ad, "kirmizi", f"günlük değişim %{degisim * 100:+.1f} (sınır %15)")
    ts = meta.get("regularMarketTime")
    donem = ((meta.get("currentTradingPeriod") or {}).get("regular") or {})
    bas, bit = donem.get("start"), donem.get("end")
    acik = isinstance(bas, (int, float)) and isinstance(bit, (int, float)) and bas <= simdi_sn <= bit
    if not isinstance(ts, (int, float)):
        return sonuc(sinif, ad, "kirmizi", "son işlem zamanı yok")
    yas = simdi_sn - ts
    beklenen = beklenen_kapanis(sinif, simdi_sn)
    if beklenen and yas > TATIL_EN_COK_SA * 3600:
        return sonuc(sinif, ad, "kirmizi", f"tatil ama son fiyat {yas / 86400:.0f} gün önce (kaynak tatilden önce durmuş)")
    if not beklenen and yas > ESIK_YAS_DK * 60:
        if acik:
            return sonuc(sinif, ad, "kirmizi", f"seans açık, son fiyat {dk_yazi(yas)} önce")
        if piyasa_takvimi(sinif, simdi_sn)[0] == "acik":
            return sonuc(sinif, ad, "kirmizi", f"takvime göre piyasa açık (Yahoo kapalı diyor), son fiyat {dk_yazi(yas)} önce")
    d = "" if degisim is None else f", değişim %{degisim * 100:+.1f}"
    return sonuc(sinif, ad, "ok", f"{fiyat:g} · {beklenen or ('seans açık' if acik else 'seans kapalı')}, yaş {dk_yazi(yas)}{d}")


def binance_degerlendir(uc_sonuclari, simdi_ms):
    """uc_sonuclari: {host: {'durum': 'ok'|'hata', 'fiyat': ..., 'kapanis_ms': ..., 'hata': ...}} → (durum, açıklama).
    İki uçtan EN AZ biri sağlam olmalı (uygulama da aynı sırayla dener)."""
    sag = [h for h, r in uc_sonuclari.items() if r.get("durum") == "ok" and isinstance(r.get("fiyat"), (int, float)) and r["fiyat"] > 0]
    notlar = []
    for h, r in uc_sonuclari.items():
        ad = h.replace("https://", "")
        if r.get("durum") == "ok":
            ky = r.get("kapanis_ms")
            yas = f", son işlem {dk_yazi((simdi_ms - ky) / 1000)} önce" if isinstance(ky, (int, float)) else ""
            notlar.append(f"{ad} tamam{yas}")
        else:
            notlar.append(f"{ad}: {r.get('hata', 'hata')}")
    if not sag:
        return "kirmizi", "iki uç da yanıt vermedi (" + "; ".join(notlar) + ")"
    # yaş: sağlam uçlardan en az biri 30 dk'dan taze olmalı
    taze = [h for h in sag if isinstance(uc_sonuclari[h].get("kapanis_ms"), (int, float)) and (simdi_ms - uc_sonuclari[h]["kapanis_ms"]) / 60000 <= ESIK_YAS_DK]
    if not taze:
        return "kirmizi", "kripto fiyatı eski (" + "; ".join(notlar) + ")"
    return "ok", "; ".join(notlar)


def gold_degerlendir(sinif, ad, j, simdi_sn):
    """api.gold-api.com/price/<SEMBOL>: {price, updatedAt}."""
    j = j if isinstance(j, dict) else {}
    fiyat = j.get("price")
    if not isinstance(fiyat, (int, float)) or isinstance(fiyat, bool) or fiyat <= 0:
        return sonuc(sinif, ad, "kirmizi", "fiyat gelmedi")
    t = zaman_oku(j.get("updatedAt"))
    if t is None:
        return sonuc(sinif, ad, "ok", f"{fiyat:g} (zaman bilgisi yok)")
    yas = simdi_sn - t
    if yas > ESIK_YAS_DK * 60:
        beklenen = beklenen_kapanis(sinif, simdi_sn)
        if beklenen and yas <= TATIL_EN_COK_SA * 3600:
            return sonuc(sinif, ad, "ok", f"{fiyat:g} · {beklenen}, yaş {dk_yazi(yas)}")
        return sonuc(sinif, ad, "kirmizi", f"fiyat {dk_yazi(yas)} eski")
    return sonuc(sinif, ad, "ok", f"{fiyat:g} · yaş {dk_yazi(yas)}")


def isyatirim_degerlendir(sinif, ad, j, seans_acik):
    """OneEndeks: [{symbol, last, dayClose}]. Seans açıkken last > 0 olmalı."""
    s = j[0] if isinstance(j, list) and j else None
    if not isinstance(s, dict):
        return sonuc(sinif, ad, "kirmizi", "yanıt boş")
    try:
        last, kap = float(s.get("last") or 0), float(s.get("dayClose") or 0)
    except (TypeError, ValueError):
        return sonuc(sinif, ad, "kirmizi", "sayı okunamadı")
    if kap <= 0:
        return sonuc(sinif, ad, "kirmizi", "önceki kapanış yok")
    if last <= 0:
        return (sonuc(sinif, ad, "kirmizi", "seans açık ama anlık fiyat 0") if seans_acik
                else sonuc(sinif, ad, "ok", "seans kapalı, anlık fiyat yok"))
    d = last / kap - 1
    if abs(d) >= ESIK_DEGISIM:
        return sonuc(sinif, ad, "kirmizi", f"günlük değişim %{d * 100:+.1f} (sınır %15)")
    return sonuc(sinif, ad, "ok", f"{last:g} · değişim %{d * 100:+.1f}")


def ecb_degerlendir(sinif, ad, xml_metin, bugun):
    """ECB eurofxref-daily.xml: USD ve TRY kuru + tarih (hafta sonu 4 güne kadar eski olabilir)."""
    try:
        kok = ET.fromstring(xml_metin)
    except ET.ParseError:
        return sonuc(sinif, ad, "kirmizi", "XML okunamadı")
    kurlar, tarih = {}, None
    for e in kok.iter():
        if e.tag.endswith("Cube") and e.get("currency"):
            try:
                kurlar[e.get("currency")] = float(e.get("rate"))
            except (TypeError, ValueError):
                pass
        if e.tag.endswith("Cube") and e.get("time"):
            tarih = e.get("time")
    if "USD" not in kurlar or "TRY" not in kurlar:
        return sonuc(sinif, ad, "kirmizi", "USD/TRY kuru yok")
    try:
        yas_gun = (bugun - datetime.strptime(tarih, "%Y-%m-%d").date()).days
    except (TypeError, ValueError):
        return sonuc(sinif, ad, "kirmizi", "tarih yok")
    if yas_gun > 5:
        return sonuc(sinif, ad, "kirmizi", f"kur {yas_gun} gün eski")
    return sonuc(sinif, ad, "ok", f"{tarih} · USD {kurlar['USD']:g} TRY {kurlar['TRY']:g}")


def kosu_dilimi(simdi_utc):
    """Günde iki koşu: 08:15Z (11:15 TSİ) = sabah, 14:45Z (17:45 TSİ) = akşam. Geç kalan cron'da da saate göre ayrılır."""
    return "sabah" if simdi_utc.hour < 12 else "aksam"


def gist_siniri_saat(simdi_utc):
    """Fon Gist'i hafta içi 07:10Z'de güncellenir (update.yml, Pzt–Cum). Eşik (saat):
    Cumartesi 54 (Cuma verisi) · Pazartesi sabahı 80 (güncelleme henüz koşmamış olabilir, Cuma verisi normal) · diğer 30."""
    gun, dilim = simdi_utc.weekday(), kosu_dilimi(simdi_utc)
    if gun in (5, 6):
        return 54
    if gun == 0 and dilim == "sabah":
        return 80
    return 30


def gist_degerlendir(sinif, ad, kayitlar, guncelleme, simdi_sn, sinir_saat):
    """Gist foy-fonlar.json: [[KOD, Ad, fiyat]] dolu + son yazım zamanı (git); eşik gist_siniri_saat'ten."""
    if not isinstance(kayitlar, list) or len(kayitlar) < 100:
        return sonuc(sinif, ad, "kirmizi", f"fon listesi boş ya da kısa ({len(kayitlar) if isinstance(kayitlar, list) else 0})")
    gecerli = [f for f in kayitlar if isinstance(f, list) and len(f) >= 3 and isinstance(f[2], (int, float)) and f[2] > 0]
    if len(gecerli) < 0.9 * len(kayitlar):
        return sonuc(sinif, ad, "kirmizi", f"geçersiz fiyatlı fon çok ({len(kayitlar) - len(gecerli)}/{len(kayitlar)})")
    t = zaman_oku(guncelleme)
    if t is None:
        return sonuc(sinif, ad, "kirmizi", "Gist güncelleme zamanı okunamadı")
    sinir = sinir_saat * 3600
    yas = simdi_sn - t
    if yas > sinir:
        return sonuc(sinif, ad, "kirmizi", f"Gist {yas / 3600:.0f} saattir güncellenmedi")
    return sonuc(sinif, ad, "ok", f"{len(gecerli)} fon · Gist yaşı {yas / 3600:.1f} sa")


def gist_yedek_degerlendir(sinif, ad, kayitlar, git_hatasi):
    """git okunamadı, liste raw adresten geldi: içerik sağlamsa BELİRSİZ (raw'da yazım zamanı yok, yaş ölçülemez),
    içerik bozuksa kırmızı."""
    s = gist_degerlendir(sinif, ad, kayitlar, "1970-01-01T00:00:00Z", 0, 1)   # yaş 0 sayılır: yalnız içerik bakılır
    if s["durum"] != "ok":
        return sonuc(sinif, ad, "kirmizi", f"git okunamadı ({git_hatasi}); yedek adres: {s['aciklama']}")
    return sonuc(sinif, ad, "atla", f"Gist yaşı ölçülemedi (git: {git_hatasi}); yedek adreste {len(kayitlar)} fon, içerik sağlam")


def iz_yazisi(iz):
    """Yanıtın teşhis satırı: durum + hız sınırı başlıkları + hata mesajı."""
    b = iz.get("basliklar") or {}
    parca = [f"{k}={b[k]}" for k in TESHIS_BASLIKLARI if b.get(k)]
    if iz.get("govde"):
        parca.append("mesaj=" + " ".join(iz["govde"].split())[:300])
    return f"HTTP {iz.get('kod')} · " + (" · ".join(parca) or "başlık yok")


def tefas_degerlendir(sinif, ad, durum_kodu, liste, onceki=None):
    """TEFAS bugünkü (Cmt: Cuma) YAT listesi: dolu olmalı. 429 = hız sınırı (kırmızı SAYILMAZ, belirsiz).
    `onceki` = (ad, liste) yalnız sabah koşusunda verilir: bugünkü liste sabah henüz yayınlanmamış olabilir; önceki iş günü
    listesi doluysa yeşil (not düşülür), o da boşsa kırmızı."""
    if durum_kodu == 429:
        return sonuc(sinif, ad, "atla", "TEFAS hız sınırı (429); denetlenemedi")
    if liste is not None and len(liste) >= 100:
        return sonuc(sinif, ad, "ok", f"{len(liste)} fon fiyatı")
    if onceki and onceki[1] is not None and len(onceki[1]) >= 100:
        return sonuc(sinif, ad, "ok", f"bugünkü liste sabah henüz yok (beklenen); {onceki[0]} listesi tamam ({len(onceki[1])} fon)")
    if liste is None:
        return sonuc(sinif, ad, "kirmizi", "TEFAS yanıt vermedi")
    return sonuc(sinif, ad, "kirmizi", f"TEFAS listesi kısa ({len(liste)})")


def zaman_oku(v):
    """ISO metni ya da epoch (sn) → epoch sn | None."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v) / (1000 if v > 1e11 else 1)
    if isinstance(v, str) and v:
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def onceki_is_gunu(gun):
    d = gun
    while True:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            return d


def tur_belirle(simdi_utc):
    """Pzt–Cum tam; Cumartesi yalnız kripto + fon; Pazar koşulmaz ama elle koşulursa cumartesi gibi."""
    return "hafta_ici" if simdi_utc.weekday() < 5 else "cumartesi"


SINIF_AD = {"BIST": "BIST", "ABD": "ABD", "DOVIZ": "Döviz", "ALTIN": "Altın", "GUMUS": "Gümüş",
            "EMTIA": "Emtia", "KRIPTO": "Kripto", "FON": "Fon", "YEDEK": "Yedek", "NOBETCI": "Nöbetçi"}


def sinif_ozeti(sonuclar):
    """Varlık türü başına tek işaret: ✓ hepsi tamam · ✗ en az biri kırmızı · ? yalnız denetlenemeyen."""
    sira, ozet = [], {}
    for s in sonuclar:
        ad = SINIF_AD.get(s["sinif"], s["sinif"])
        if ad not in ozet:
            sira.append(ad)
            ozet[ad] = "ok"
        if s["durum"] == "kirmizi":
            ozet[ad] = "kirmizi"
        elif s["durum"] == "atla" and ozet[ad] == "ok":
            ozet[ad] = "belirsiz"
    isaret = {"ok": "✓", "kirmizi": "✗", "belirsiz": "?"}
    return {ad: isaret[ozet[ad]] for ad in sira}


def ozet_kur(sonuclar, simdi_utc, tur):
    """Tek özet: tur, zaman, durum, kırmızılar, kule satırı (TSİ saatiyle)."""
    kirmizi = [s for s in sonuclar if s["durum"] == "kirmizi"]
    atla = [s for s in sonuclar if s["durum"] == "atla"]
    tsi = (simdi_utc + timedelta(hours=3)).strftime("%H:%M")
    if kirmizi:
        satir = f"Canlı fiyat ✗ {tsi}: " + "; ".join(f"{s['ad']} {s['aciklama']}" for s in kirmizi[:4])
    else:
        satir = f"Canlı fiyat ✓ {tsi}"
    tatil = [SINIF_AD[s] for s in ("BIST", "ABD", "DOVIZ", "ALTIN", "GUMUS", "EMTIA")
             if tur == "hafta_ici" and beklenen_kapanis(s, simdi_utc.timestamp())]
    if tatil:
        satir += f" · beklenen kapanış: {', '.join(tatil)}"
    return {
        "zaman": simdi_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tur": tur,
        "dilim": kosu_dilimi(simdi_utc),
        "durum": "kirmizi" if kirmizi else "yesil",
        "kule_satiri": satir,
        "kosu_no": os.environ.get("GITHUB_RUN_NUMBER", ""),
        "kosu_kimligi": os.environ.get("GITHUB_RUN_ID", ""),
        "siniflar": sinif_ozeti(sonuclar),
        "kirmizilar": kirmizi,
        "belirsiz": atla,
        "tatil": tatil,
        # Kuleye OLAY: tatil kırmızıdan düşüldüğü için kalan her kırmızı gerçek aksamadır. Sonucu kuleye taşıyan görev
        # bu alan doluysa satırın yanında olay da açar; yeşilde None.
        "olay": {"baslik": f"Canlı fiyat aksaması {tsi}: " + ", ".join(dict.fromkeys(SINIF_AD.get(s["sinif"], s["sinif"]) for s in kirmizi)),
                 "maddeler": [f"{s['ad']}: {s['aciklama']}" for s in kirmizi]} if kirmizi else None,
        "maddeler": sonuclar,
    }


def defter_ekle(eski, ozet, en_cok=8):
    """Koşu defteri (`saglik-sonuc/sonuclar.json`): son `en_cok` koşunun kısa kaydı, en yenisi sonda. Aynı koşu kimliği
    iki kez eklenmez (yeniden çalıştırma eskisinin yerini alır). Kule iki koşuyu (sabah + akşam) buradan gösterir."""
    kayit = {k: ozet.get(k) for k in ("zaman", "kosu_no", "kosu_kimligi", "dilim", "tur", "durum", "kule_satiri", "siniflar", "tatil", "olay")}
    kayit["kirmizilar"] = [{"ad": x.get("ad"), "aciklama": x.get("aciklama")} for x in (ozet.get("kirmizilar") or [])[:6]]
    liste = [x for x in (eski if isinstance(eski, list) else []) if isinstance(x, dict)]
    kid = kayit.get("kosu_kimligi")
    if kid:
        liste = [x for x in liste if x.get("kosu_kimligi") != kid]
    liste.append(kayit)
    return liste[-en_cok:]


# ── ABD günlük değişim: uygulamanın önceki kapanış yolunun taklidi (ağsız, test edilir) ─────────
# Kaynak: FinansalOzgurluk services/marketPolicy.js (usEquityStatus, oncekiIslemGunu, sonTamamlananSeans) ve
# services/prices.js (findPrevSessionClose, metaKapanisiyla, fetchStockPrice YHisse dalı). Uygulama günlük
# değişimi YALNIZ önceki kapanışın günü takvimdeki beklenen seansa eşitse gösterir; değilse gizler (17 Tem kuralı).
# 23 Ara 2026 arızası: Yahoo 1d barında 22 Ara `close: null` → önceki kapanış 21 Ara → değişim gizli.
def _ikinci_pazar_gibi(yil, ay, n):
    say = 0
    for g in range(1, 32):
        try:
            d = datetime(yil, ay, g, tzinfo=timezone.utc)
        except ValueError:
            break
        if d.weekday() == 6:
            say += 1
            if say == n:
                return g
    return None


def abd_yaz_saati(ms):
    """Mart'ın 2. Pazar'ı 07:00Z → Kasım'ın 1. Pazar'ı 06:00Z (marketPolicy isUsDST)."""
    yil = datetime.fromtimestamp(ms / 1000, timezone.utc).year
    bas = datetime(yil, 3, _ikinci_pazar_gibi(yil, 3, 2), 7, tzinfo=timezone.utc).timestamp() * 1000
    bit = datetime(yil, 11, _ikinci_pazar_gibi(yil, 11, 1), 6, tzinfo=timezone.utc).timestamp() * 1000
    return bas <= ms < bit


def duvar(ms, ofset_saat):
    d = datetime.fromtimestamp(ms / 1000, timezone.utc) + timedelta(hours=ofset_saat)
    return {"yil": d.year, "hg": (d.weekday() + 1) % 7, "dk": d.hour * 60 + d.minute, "gun": d.strftime("%Y-%m-%d")}


def et(ms):
    return duvar(ms, -4 if abd_yaz_saati(ms) else -5)


def abd_seans(ms):
    """(seans, seans_gunu): 'kapali' | 'bilinmiyor' | 'oncesi' | 'canli' | 'sonrasi' (marketPolicy usEquityStatus)."""
    e, tr = et(ms), duvar(ms, 3)
    if e["hg"] in (0, 6):
        return "kapali", e["gun"]
    tatil = ABD_TATIL.get(e["yil"])
    if tatil is None:
        return "bilinmiyor", e["gun"]
    if e["gun"] in tatil:
        return "kapali", e["gun"]
    if e["dk"] < 570:
        return "oncesi", e["gun"]
    if e["dk"] < 960:
        return "canli", e["gun"]
    kapanis_ms = ms - (e["dk"] - 960) * 60000
    return ("sonrasi" if duvar(kapanis_ms, 3)["gun"] == tr["gun"] else "oncesi"), e["gun"]


def abd_onceki_islem_gunu(gun):
    """Verilen günden önceki ilk ABD işlem günü; takvim bilinmiyorsa None (marketPolicy oncekiIslemGunu)."""
    try:
        d = datetime.strptime(gun, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    for _ in range(15):
        d -= timedelta(days=1)
        if d.weekday() >= 5:
            continue
        tatil = ABD_TATIL.get(d.year)
        if tatil is None:
            return None
        if d.isoformat() in tatil:
            continue
        return d.isoformat()
    return None


def abd_beklenen(ms):
    """(uygulamanın piyasa durumu 'pre'|'open'|'after'|'closed', beklenen önceki kapanış günü, son_gun sınırı)."""
    seans, gun = abd_seans(ms)
    durum = {"oncesi": "pre", "canli": "open", "bilinmiyor": "open", "sonrasi": "after"}.get(seans, "closed")
    kapali = durum in ("pre", "closed")
    onceki = None if seans == "bilinmiyor" else abd_onceki_islem_gunu(gun)
    son_gun = None
    if kapali:   # sonTamamlananSeans: kapanış sonrası TR gecesinde bugünün seansı tamamlanmıştır
        son_gun = gun if (seans == "oncesi" and et(ms)["dk"] >= 960) else onceki
    return durum, (son_gun if kapali else onceki), son_gun


def bar_onceki(res, ms, son_gun=None):
    """findPrevSessionClose: bugünden (ya da son_gun'den) yeni barı ve boş barı atla → (kapanış, gün, önceki, önceki gün)."""
    res = res if isinstance(res, dict) else {}
    ts = res.get("timestamp") or []
    cl = (((res.get("indicators") or {}).get("quote") or [{}])[0] or {}).get("close") or []
    bugun = et(ms)["gun"]
    bulunan = []
    for i in range(min(len(ts), len(cl)) - 1, -1, -1):
        if len(bulunan) >= 2:
            break
        g = et(ts[i] * 1000)["gun"]
        if (g > son_gun) if son_gun else (g >= bugun):
            continue
        c = cl[i]
        if not isinstance(c, (int, float)) or isinstance(c, bool) or c <= 0:
            continue
        if bulunan and bulunan[0][1] == g:
            continue
        bulunan.append((round(c, 4), g))
    if not bulunan:
        return None, None, None, None
    o = bulunan[1] if len(bulunan) > 1 else (None, None)
    return bulunan[0][0], bulunan[0][1], o[0], o[1]


def meta_kapanisiyla(res, ms, f, son_gun=None):
    """metaKapanisiyla: kapalı piyasada meta fiyatı, bulunan bardan yeni ve 16:00 ET sonrası ise o günün kapanışıdır."""
    meta = (res or {}).get("meta") or {}
    fiyat, t = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    if not isinstance(fiyat, (int, float)) or fiyat <= 0 or not isinstance(t, (int, float)) or t <= 0:
        return f
    p, bugun = et(t * 1000), et(ms)["gun"]
    if (p["gun"] > son_gun) if son_gun else (p["gun"] >= bugun):
        return f
    if f[1] and p["gun"] <= f[1]:
        return f
    if p["dk"] < 960:
        return f
    return round(fiyat, 4), p["gun"], f[0], f[1]


def abd_onceki_kapanis(gunluk, saatlik, ms, yeni):
    """Uygulamanın fetchStockPrice önceki kapanışı → (kapanış, gün). yeni=False: 1.8.3 (saatlik yalnız hiç bar yoksa);
    yeni=True: PR #928 (bar beklenenden eskiyse de saatlik; yalnız beklenen günü verirse alınır).
    `saatlik` None ise o yol cevapsız sayılır."""
    durum, beklenen, son_gun = abd_beklenen(ms)
    kapali = durum in ("pre", "closed")
    f = bar_onceki(gunluk, ms, son_gun)
    if kapali:
        f = meta_kapanisiyla(gunluk, ms, f, son_gun)
    prev, gun = f[0], f[1]
    eski_bar = bool(prev and gun and beklenen and gun < beklenen)
    if not prev or (yeni and eski_bar):
        if saatlik is not None:
            s = bar_onceki(saatlik, ms, son_gun)
            if not prev:
                prev, gun = s[0], s[1]
            elif s[0] and s[1] == beklenen:
                prev, gun = s[0], s[1]
    return prev, gun


def saatlik_gerekir(gunluk, ms):
    """Eski ya da yeni yol saatliğe gider mi (gereksiz istek atmamak için)."""
    durum, beklenen, son_gun = abd_beklenen(ms)
    f = bar_onceki(gunluk, ms, son_gun)
    if durum in ("pre", "closed"):
        f = meta_kapanisiyla(gunluk, ms, f, son_gun)
    return (not f[0]) or bool(f[1] and beklenen and f[1] < beklenen)


def abd_degisim_degerlendir(ad, gunluk, saatlik, ms):
    """Günlük değişim (kapalıyken: son seansın değişimi) gösterilebilir mi — 1.8.3 ve #928 ayrı ayrı.
    İkisinden biri gizliyse kırmızı: kullanıcıların çoğu 1.8.3'te, düzeltme de gizliyorsa sorun büyük."""
    durum, beklenen, _ = abd_beklenen(ms)
    if beklenen is None:
        return sonuc("ABD", f"{ad} günlük değişim", "atla", "takvim bilinmiyor (uygulama da gizler); denetlenemedi")
    if not isinstance(gunluk, dict):
        return sonuc("ABD", f"{ad} günlük değişim", "kirmizi", "günlük değişim gizli: Yahoo günlük cevabı yok")
    sonuclar = {}
    for etiket, yeni in (("1.8.3", False), ("#928", True)):
        prev, gun = abd_onceki_kapanis(gunluk, saatlik, ms, yeni)
        sonuclar[etiket] = (prev, gun, bool(prev) and gun == beklenen)
    parca = [f"{e}: {'görünür' if g else 'GİZLİ'} (önceki {d or 'yok'})" for e, (_, d, g) in sonuclar.items()]
    metin = f"beklenen {beklenen}, piyasa {durum} · " + " · ".join(parca)
    if all(g for _, _, g in sonuclar.values()):
        return sonuc("ABD", f"{ad} günlük değişim", "ok", metin)
    return sonuc("ABD", f"{ad} günlük değişim", "kirmizi", "günlük değişim gizli: " + metin)


# ── Günlük değişim REFERANSI bulunabiliyor mu (ağsız, test edilir) ──────────────────────────────
# "Fiyat geldi" yetmez: uygulama değişimi bir referansa göre gösterir, referans yoksa ekranda değişim yoktur.
def tr_gun(sn):
    return duvar(sn * 1000, 3)["gun"]


def tr_gece_sn(simdi_sn):
    return (int(simdi_sn) + 3 * 3600) // 86400 * 86400 - 3 * 3600


def dolu_barlar(res):
    """Yahoo chart cevabı → [(bar başlangıcı sn, kapanış)], boş kapanışlar atılır."""
    res = res if isinstance(res, dict) else {}
    ts = res.get("timestamp") or []
    cl = (((res.get("indicators") or {}).get("quote") or [{}])[0] or {}).get("close") or []
    return [(t, c) for t, c in zip(ts, cl) if isinstance(c, (int, float)) and not isinstance(c, bool) and c > 0]


def onceki_hafta_ici(simdi_sn):
    return onceki_is_gunu(datetime.strptime(tr_gun(simdi_sn), "%Y-%m-%d").date()).isoformat()


def meta_onceki_kapanis(gunluk1, simdi_sn, gun=tr_gun):
    """range=1d cevabının önceki kapanışı; cevap bugüne ait değilse None."""
    res = gunluk1 if isinstance(gunluk1, dict) else {}
    meta = res.get("meta") or {}
    cp = meta.get("chartPreviousClose")
    bas = (res.get("timestamp") or [None])[0] or ((meta.get("currentTradingPeriod") or {}).get("regular") or {}).get("start")
    if not isinstance(cp, (int, float)) or cp <= 0 or not bas or gun(bas) != gun(simdi_sn):
        return None
    return cp


def gece_referansi_degerlendir(sinif, ad, bes_dk, saatlik, gunluk, gunluk1, simdi_sn):
    """Emtia/döviz: TR 00:00 referansı. 1.8.4 yalnız 5 dk serisini okur; 1.8.5 (#970) sırayla 60 dk barı, önceki
    günün kapanışı ve (yalnız döviz) önceki kapanış alanına düşer. 5 dk ya da 1g serisi boşsa kırmızı."""
    ad = f"{ad} günlük değişim"
    bes, gun = dolu_barlar(bes_dk), dolu_barlar(gunluk)
    if bes and gun:
        return sonuc(sinif, ad, "ok", f"referans var (5 dk {len(bes)} bar, 1g {len(gun)} bar)")
    # Tatilde o günün 5 dk barı yoktur; günlük seri yine dolu olmalı (boşsa kaynak arızasıdır, tatil onu açıklamaz).
    kapanis = beklenen_kapanis(sinif, simdi_sn)
    if gun and kapanis and piyasa_takvimi(sinif, simdi_sn)[0] == "tatil":
        return sonuc(sinif, ad, "ok", f"{kapanis}; 5 dk serisi boş, günlük seri tamam ({len(gun)} bar)")
    gece, beklenen = tr_gece_sn(simdi_sn), onceki_hafta_ici(simdi_sn)
    if bes:
        yol = "5 dk"
    elif any(abs(t + 3600 - gece) <= 3 * 3600 for t, _ in dolu_barlar(saatlik)):
        yol = "60 dk barı"
    elif any(beklenen <= tr_gun(t) < tr_gun(simdi_sn) for t, _ in gun):
        yol = "günlük kapanış"
    elif sinif == "DOVIZ" and meta_onceki_kapanis(gunluk1, simdi_sn):
        yol = "önceki kapanış alanı"
    else:
        yol = None
    bos = " ve ".join(x for x, b in (("5 dk", bes), ("1g", gun)) if not b)
    return sonuc(sinif, ad, "kirmizi", f"{bos} serisi boş · 1.8.4: {'görünür' if bes else 'günlük değişim GİZLİ'} · "
                                       f"1.8.5: {'görünür (' + yol + ')' if yol else 'yalnız son seans/cihaz kaydı'}")


def kripto_referansi_degerlendir(ad, mumlar, gun_ucu, simdi_sn):
    """Kripto: TR 00:00'da açılan 1 saatlik mum; yedek Binance'in TR günü açılışı (1.8.5)."""
    ad, gece_ms = f"{ad} günlük değişim", tr_gece_sn(simdi_sn) * 1000

    def art(v):
        try:
            return float(v) > 0
        except (TypeError, ValueError):
            return False
    mum = mumlar[0] if isinstance(mumlar, list) and mumlar and isinstance(mumlar[0], list) and len(mumlar[0]) > 1 else None
    if mum and mum[0] == gece_ms and art(mum[1]):
        return sonuc("KRIPTO", ad, "ok", "referans var (00:00 mumu)")
    g = gun_ucu if isinstance(gun_ucu, dict) else {}
    yedek = g.get("openTime") == gece_ms and art(g.get("openPrice"))
    return sonuc("KRIPTO", ad, "kirmizi", "00:00 mumu yok · 1.8.4: günlük değişim GİZLİ ya da yanlış saatten · 1.8.5: "
                                          + ("görünür (gün açılışı)" if yedek else "yalnız son seans/cihaz kaydı"))


def bist_onceki_islem_gunu(gun):
    """Verilen günden önceki ilk BIST işlem günü; takvim bilinmiyorsa None."""
    d = datetime.strptime(gun, "%Y-%m-%d").date()
    for _ in range(15):
        d = onceki_is_gunu(d)
        if d.year not in BIST_TATIL:
            return None
        if d.isoformat() not in BIST_TATIL[d.year]:
            return d.isoformat()
    return None


def bist_islem_gunu_mu(gun):
    d = datetime.strptime(gun, "%Y-%m-%d").date()
    return None if d.year not in BIST_TATIL else d.weekday() < 5 and gun not in BIST_TATIL[d.year]


def bist_degisim_degerlendir(ad, gunluk, gunluk1, simdi_sn):
    """BIST: önceki kapanışın günü takvimdeki önceki işlem günü mü. Seans içinde günlük bar boşsa uygulama range=1d
    cevabının önceki kapanışına düşer; o da yoksa değişim gizlenir."""
    ad, bugun = f"{ad} günlük değişim", tr_gun(simdi_sn)
    beklenen = bist_onceki_islem_gunu(bugun)
    acik = bist_islem_gunu_mu(bugun)
    if beklenen is None or acik is None:
        return sonuc("BIST", ad, "atla", "takvim bilinmiyor; denetlenemedi")
    if not acik:
        return sonuc("BIST", ad, "ok", f"{beklenen_kapanis('BIST', simdi_sn) or 'hafta sonu'}; son seans gösterilir")
    gunler = [tr_gun(t) for t, _ in dolu_barlar(gunluk) if tr_gun(t) < bugun]
    if gunler and gunler[-1] == beklenen:
        return sonuc("BIST", ad, "ok", f"referans var (önceki kapanış {beklenen})")
    if meta_onceki_kapanis(gunluk1, simdi_sn):
        return sonuc("BIST", ad, "ok", f"referans var (1g barı {gunler[-1] if gunler else 'boş'}, yedek önceki kapanış alanı)")
    return sonuc("BIST", ad, "kirmizi", f"günlük değişim gizli: beklenen {beklenen}, bulunan {gunler[-1] if gunler else 'yok'}")


def fon_degisim_degerlendir(onceki_gun, durum_kodu, liste):
    """Fon: günlük değişim önceki işlem gününün fiyatına göredir; o günün listesi yoksa değişim gösterilemez."""
    ad = "Fon günlük değişim"
    if durum_kodu == 429:
        return sonuc("FON", ad, "atla", "TEFAS hız sınırı (429); denetlenemedi")
    if liste is not None and len(liste) >= 100:
        return sonuc("FON", ad, "ok", f"referans var ({onceki_gun} listesi, {len(liste)} fon)")
    return sonuc("FON", ad, "kirmizi", f"günlük değişim gizli: {onceki_gun} listesi {'yok' if liste is None else f'kısa ({len(liste)})'}")


# ── Ağ (GitHub'da koşar) ──────────────────────────────────────────────────
def hata_govdesi(e):
    try:
        return e.read(2000).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 — teşhis metni okunamazsa denetim etkilenmez
        return ""


def getir(url, baslik=None, govde=None, yeniden=1, iz=None):
    """(durum_kodu, gövde_metni) | (None, hata). Bir kez yeniden dener (5 sn sonra).
    `iz` (dict) verilirse son yanıtın kodu, başlıkları ve hata gövdesi içine yazılır (teşhis)."""
    son = (None, "bilinmeyen hata")
    for deneme in range(yeniden + 1):
        try:
            istek = urllib.request.Request(url, data=govde, headers=baslik or UA, method="POST" if govde is not None else "GET")
            with urllib.request.urlopen(istek, timeout=ZAMAN_ASIMI) as r:
                if iz is not None:
                    iz.update(kod=r.status, basliklar={k.lower(): v for k, v in r.headers.items()}, govde="")
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            son = (e.code, f"HTTP {e.code}")
            if iz is not None:
                iz.update(kod=e.code, basliklar={k.lower(): v for k, v in (e.headers or {}).items()}, govde=hata_govdesi(e))
            if e.code == 429:
                return son
        except Exception as e:  # noqa: BLE001 — ağ hatası kırmızıya dönüşür, betik düşmez
            son = (None, f"{type(e).__name__}: {e}")
        if deneme < yeniden:
            time.sleep(5)
    return son


def json_getir(url, baslik=None, iz=None):
    kod, metin = getir(url, baslik, iz=iz)
    if kod != 200:
        return kod, None, metin
    try:
        return kod, json.loads(metin), ""
    except ValueError:
        return kod, None, "JSON okunamadı"


def gist_git():
    """(liste | None, son yazım epoch sn | None, hata). Bir kez dener; olmazsa çağıran raw adrese geçer. Yalnız OKUR."""
    ortam = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        with tempfile.TemporaryDirectory() as k:
            hedef = os.path.join(k, "gist")
            for komut in (["git", "clone", "-q", "--depth", "1", GIST_GIT, hedef], ["git", "-C", hedef, "log", "-1", "--format=%ct"]):
                r = subprocess.run(komut, capture_output=True, text=True, timeout=ZAMAN_ASIMI, env=ortam)
                if r.returncode != 0:
                    return None, None, " ".join(r.stderr.split())[:200] or f"git çıkış {r.returncode}"
            with open(os.path.join(hedef, GIST_YAT_DOSYA), encoding="utf-8") as f:
                return json.load(f), int(r.stdout.strip()), ""
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return None, None, type(e).__name__


def gist_raw(iz):
    return json_getir(GIST_RAW, {"User-Agent": "foy-canli-fiyat"}, iz)


def gist_kontrol(simdi_sn, sinir_saat):
    sinif, ad = "FON", "Gist foy-fonlar.json"
    kayitlar, yazim, git_hatasi = gist_git()
    if not git_hatasi:
        return gist_degerlendir(sinif, ad, kayitlar, yazim, simdi_sn, sinir_saat)
    print(f"Gist teşhis · git: {git_hatasi}")
    iz = {}
    kod, kayitlar, hata = gist_raw(iz)
    if kayitlar is None:
        print(f"Gist teşhis · raw: {iz_yazisi(iz) if iz else hata}")
        return sonuc(sinif, ad, "kirmizi", f"Gist okunamadı (git: {git_hatasi}; yedek adres: {hata or kod})")
    return gist_yedek_degerlendir(sinif, ad, kayitlar, git_hatasi)


def gist_tani():
    """Yalnız dal koşusu: raw yedek gerçekten çalışıyor mu, hata olunca teşhis satırı dolu mu. Çıkış 0 = ikisi de tamam."""
    iz, iz2 = {}, {}
    _, kayitlar, hata = gist_raw(iz)
    s = gist_yedek_degerlendir("FON", "raw", kayitlar, "deneme")
    print(f"1) Raw yedek: {s['durum']} · {s['aciklama']} · {iz_yazisi(iz)} {hata}")
    json_getir(GIST_RAW + ".yok", {"User-Agent": "foy-canli-fiyat"}, iz2)
    print(f"2) Bilerek hatalı istek: {iz_yazisi(iz2)}")
    return 0 if s["durum"] == "atla" and iz2.get("kod") == 404 else 1


def yahoo_kontrol(sinif, sembol, ad, simdi_sn):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sembol}?interval=1d&range=1d&_={int(simdi_sn * 1000)}"
    kod, j, hata = json_getir(url, {"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    if j is None:
        return sonuc(sinif, ad, "kirmizi", f"yanıt yok ({hata or kod})")
    res = (((j.get("chart") or {}).get("result")) or [None])[0]
    return yahoo_degerlendir(sinif, ad, (res or {}).get("meta"), simdi_sn)


def abd_degisim_kontrol(sembol, ad, simdi_sn):
    """Uygulamanın uçları: 1d/10d (her zaman) + 1h/5d (yalnız eski ya da yeni yol isterse)."""
    ms = simdi_sn * 1000
    ua = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    _, j, _ = json_getir(f"https://query1.finance.yahoo.com/v8/finance/chart/{sembol}?interval=1d&range=10d&_={int(ms)}", ua)
    gunluk = ((((j or {}).get("chart") or {}).get("result")) or [None])[0] if isinstance(j, dict) else None
    saatlik = None
    if isinstance(gunluk, dict) and saatlik_gerekir(gunluk, ms):
        _, j2, _ = json_getir(f"https://query1.finance.yahoo.com/v8/finance/chart/{sembol}?interval=1h&range=5d&_={int(ms)}", ua)
        saatlik = ((((j2 or {}).get("chart") or {}).get("result")) or [None])[0] if isinstance(j2, dict) else None
    return abd_degisim_degerlendir(ad, gunluk, saatlik, ms)


def yahoo_seri(sembol, sorgu):
    _, j, _ = json_getir(f"https://query1.finance.yahoo.com/v8/finance/chart/{sembol}?{sorgu}",
                         {"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    return (((j.get("chart") or {}).get("result")) or [None])[0] if isinstance(j, dict) else None


def gece_referansi_kontrol(sinif, sembol, ad, simdi_sn):
    """Uygulamanın uçları: 5 dk/2g + 1g (tarih aralıklı); 60 dk ve 1g/1g yalnız 5 dk boşsa."""
    ms, sn, gece = int(simdi_sn * 1000), int(simdi_sn), tr_gece_sn(simdi_sn)
    bes = yahoo_seri(sembol, f"interval=5m&range=2d&_={ms}")
    gunluk = yahoo_seri(sembol, f"interval=1d&period1={sn - 20 * 86400}&period2={sn}")
    saatlik = gunluk1 = None
    if not dolu_barlar(bes):
        saatlik = yahoo_seri(sembol, f"interval=60m&period1={gece - 3 * 3600}&period2={gece + 2 * 3600}")
        gunluk1 = yahoo_seri(sembol, f"interval=1d&range=1d&_={ms}") if sinif == "DOVIZ" else None
    return gece_referansi_degerlendir(sinif, ad, bes, saatlik, gunluk, gunluk1, simdi_sn)


def bist_degisim_kontrol(sembol, ad, simdi_sn):
    ms = int(simdi_sn * 1000)
    gunluk = yahoo_seri(sembol, f"interval=1d&range=10d&_={ms}")
    s = bist_degisim_degerlendir(ad, gunluk, None, simdi_sn)
    if s["durum"] != "kirmizi":
        return s
    return bist_degisim_degerlendir(ad, gunluk, yahoo_seri(sembol, f"interval=1d&range=1d&_={ms}"), simdi_sn)


def kripto_referansi_kontrol(sembol, simdi_sn):
    # ⚠️ Binance'e zaman damgası parametresi YOK (-1104).
    def ilk(yol):
        for taban in BINANCE:
            _, j, _ = json_getir(f"{taban}{yol}", {"User-Agent": "Mozilla/5.0"})
            if j:
                return j
        return None
    mumlar = ilk(f"/api/v3/klines?symbol={sembol}&interval=1h&startTime={tr_gece_sn(simdi_sn) * 1000}&limit=1")
    s = kripto_referansi_degerlendir(sembol, mumlar, None, simdi_sn)
    if s["durum"] == "ok":
        return s
    return kripto_referansi_degerlendir(sembol, mumlar, ilk(f"/api/v3/ticker/tradingDay?symbol={sembol}&timeZone=3"), simdi_sn)


def binance_kontrol(sembol, simdi_ms):
    uclar = {}
    for taban in BINANCE:
        # ⚠️ Binance'e ek parametre YOK (-1104). 24hr ucu closeTime verir (uygulamanın ticker/price'ı da aynı ailedendir).
        kod, j, hata = json_getir(f"{taban}/api/v3/ticker/24hr?symbol={sembol}", {"User-Agent": "Mozilla/5.0"})
        if isinstance(j, dict) and j.get("lastPrice") is not None:
            try:
                uclar[taban] = {"durum": "ok", "fiyat": float(j["lastPrice"]), "kapanis_ms": float(j.get("closeTime") or 0) or None}
            except (TypeError, ValueError):
                uclar[taban] = {"durum": "hata", "hata": "sayı okunamadı"}
        else:
            uclar[taban] = {"durum": "hata", "hata": hata or f"HTTP {kod}"}
    durum, aciklama = binance_degerlendir(uclar, simdi_ms)
    return sonuc("KRIPTO", f"{sembol} (Binance)", durum, aciklama)


def tefas_liste(gun):
    """TEFAS YAT listesi → (durum_kodu, resultList | None). Tek istek, yeniden deneme yok (hız sınırı)."""
    govde = json.dumps({"dil": "TR", "fonTipi": "YAT", "fonKod": None, "fonGrup": None, "basTarih": gun.strftime("%Y%m%d"),
                        "bitTarih": gun.strftime("%Y%m%d"), "fonTurAciklama": None, "fonTurKod": None, "fonUnvanTip": None,
                        "kurucuKod": None, "sfonTurKod": None}).encode()
    kod, metin = getir(TEFAS_LISTE, {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json", "Accept": "application/json",
                                     "Origin": "https://www.tefas.gov.tr", "Referer": "https://www.tefas.gov.tr/tr/fon-verileri?fundType=YAT"}, govde, yeniden=0)
    liste = None
    if kod == 200:
        try:
            liste = (json.loads(metin) or {}).get("resultList")
        except ValueError:
            liste = None
    return kod, liste


def kontrol_et(tur, simdi_utc):
    simdi_sn = simdi_utc.timestamp()
    sonuclar = []
    hafta_ici = tur == "hafta_ici"
    if hafta_ici:
        for sinif, sembol, ad in YAHOO:
            sonuclar.append(yahoo_kontrol(sinif, sembol, ad, simdi_sn))
        for sembol, ad in ABD_DEGISIM:
            sonuclar.append(abd_degisim_kontrol(sembol, ad, simdi_sn))
        for sinif, sembol, ad in GECE_REFERANSI:
            sonuclar.append(gece_referansi_kontrol(sinif, sembol, ad, simdi_sn))
        for sembol, ad in BIST_DEGISIM:
            sonuclar.append(bist_degisim_kontrol(sembol, ad, simdi_sn))
        for sinif, sembol, ad in GOLD_API:
            kod, j, hata = json_getir(f"https://api.gold-api.com/price/{sembol}")
            sonuclar.append(gold_degerlendir(sinif, ad, j, simdi_sn) if j is not None else sonuc(sinif, ad, "kirmizi", f"yanıt yok ({hata or kod})"))
        # ALTINS1: BIST seansı 10:00-18:00 TSİ; tatilde ve yarım günün kapanışından sonra anlık fiyat beklenmez
        bist_acik = 10 <= (simdi_utc + timedelta(hours=3)).hour < 18 and not beklenen_kapanis("BIST", simdi_sn)
        kod, j, hata = json_getir("https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/OneEndeks?endeks=ALTINS1")
        sonuclar.append(isyatirim_degerlendir("BIST", "ALTINS1 (İş Yatırım)", j, bist_acik) if j is not None
                        else sonuc("BIST", "ALTINS1 (İş Yatırım)", "kirmizi", f"yanıt yok ({hata or kod})"))
        kod, metin = getir("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml", {"User-Agent": "Mozilla/5.0"})
        sonuclar.append(ecb_degerlendir("YEDEK", "ECB eurofxref", metin, simdi_utc.date()) if kod == 200
                        else sonuc("YEDEK", "ECB eurofxref", "kirmizi", f"yanıt yok ({metin or kod})"))
    for sembol in ("BTCUSDT", "ETHUSDT"):
        sonuclar.append(binance_kontrol(sembol, simdi_sn * 1000))
        sonuclar.append(kripto_referansi_kontrol(sembol, simdi_sn))
    kod, j, hata = json_getir("https://api.gold-api.com/price/BTC")
    sonuclar.append(gold_degerlendir("YEDEK", "gold-api BTC (yedek)", j, simdi_sn) if j is not None
                    else sonuc("YEDEK", "gold-api BTC (yedek)", "kirmizi", f"yanıt yok ({hata or kod})"))
    # fon: Gist içeriği + güncelleme zamanı; eşik güne ve koşu dilimine göre (gist_siniri_saat)
    sinir_saat = gist_siniri_saat(simdi_utc)
    sonuclar.append(gist_kontrol(simdi_sn, sinir_saat))
    # TEFAS: bugünkü YAT listesi (Cmt: Cuma); sabah koşusunda liste henüz yoksa önceki iş günü de kabul (yalnız bir ek istek)
    # BIST tatilinde liste yayınlanmaz → son işlem günü (yılbaşı ertesi yanlış alarm vermesin).
    bugun = simdi_utc.date().isoformat()
    gun = bugun if bist_islem_gunu_mu(bugun) else (bist_onceki_islem_gunu(bugun) or onceki_is_gunu(simdi_utc.date()).isoformat())
    og = bist_onceki_islem_gunu(gun) or onceki_is_gunu(datetime.strptime(gun, "%Y-%m-%d").date()).isoformat()
    kod, liste = tefas_liste(datetime.strptime(gun, "%Y-%m-%d").date())
    time.sleep(2)   # TEFAS hız sınırına saygı
    k2, l2 = tefas_liste(datetime.strptime(og, "%Y-%m-%d").date())   # günlük değişimin referansı (31 Ara)
    onceki = (og, l2) if kosu_dilimi(simdi_utc) == "sabah" and gun == bugun else None
    sonuclar.append(tefas_degerlendir("FON", f"TEFAS {gun} listesi", kod, liste, onceki))
    sonuclar.append(fon_degisim_degerlendir(og, k2, l2))
    return sonuclar


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cikti", default="canli-fiyat-sonuc.json")
    ap.add_argument("--tur", choices=["hafta_ici", "cumartesi"])
    ap.add_argument("--defter-eski", default="", help="önceki sonuclar.json (varsa)")
    ap.add_argument("--defter", default="sonuclar.json", help="koşu defteri çıktısı")
    ap.add_argument("--gist-tani", action="store_true", help="yalnız Gist raw yedek + teşhis denemesi (dal koşusu)")
    a = ap.parse_args(argv)
    if a.gist_tani:
        return gist_tani()
    simdi = datetime.now(timezone.utc)
    tur = a.tur or tur_belirle(simdi)
    try:
        sonuclar = kontrol_et(tur, simdi)
    except Exception as e:  # noqa: BLE001 — beklenmeyen hata da kuleye "hata verdi" olarak düşer, sessiz kalmaz
        sonuclar = [sonuc("NOBETCI", "nöbetçi", "kirmizi", f"nöbetçi hata verdi: {type(e).__name__}: {e}")]
    ozet = ozet_kur(sonuclar, simdi, tur)
    with open(a.cikti, "w", encoding="utf-8") as f:
        json.dump(ozet, f, ensure_ascii=False, indent=2)
    eski = []
    if a.defter_eski:
        try:
            eski = json.load(open(a.defter_eski, encoding="utf-8"))
        except (OSError, ValueError):
            eski = []
    with open(a.defter, "w", encoding="utf-8") as f:
        json.dump(defter_ekle(eski, ozet), f, ensure_ascii=False, indent=2)
    for s in sonuclar:
        print(f"{'OK ' if s['durum'] == 'ok' else ('---' if s['durum'] == 'atla' else 'XXX')} {s['sinif']:6} {s['ad']}: {s['aciklama']}")
    print(ozet["kule_satiri"])
    return 1 if ozet["durum"] == "kirmizi" else 0


if __name__ == "__main__":
    sys.exit(main())
