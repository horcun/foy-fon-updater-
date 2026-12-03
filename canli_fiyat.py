"""Canlı fiyat sağlık nöbetçisi (Orçun, 3 Ara 2026: "50 ücretli abone … canlı fiyat gösteriminde bir
aksama var mı testini günde bir kere"; tasarım: kule ajanda/genel_mudur--canli-fiyat-saglik-kontrolu).

Ne yapar: FÖY uygulamasının KENDİ fiyat uçlarını (FinansalOzgurluk services/prices.js,
kapanisUzlasi.js, tefasDogrudan.js, fonListesi.js) temsilci sembollerle sorgular ve her biri için üç şeye bakar:
fiyat geldi mi · fiyatın yaşı (seans açıkken <= 30 dk) · günlük değişim makul mü (|%| < 15).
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
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

ESIK_YAS_DK = 30          # seans açıkken fiyatın en çok yaşı
ESIK_DEGISIM = 0.15       # günlük değişim |%| üst sınırı
GIST_ID = "a507936dc7a68ae1f9e49c5e4c7e2190"     # foy-fon-updater- Gist'i (update_fon.py ile aynı)
GIST_YAT_DOSYA = "foy-fonlar.json"
ZAMAN_ASIMI = 20
TEFAS_LISTE = "https://www.tefas.gov.tr/api/funds/fonGnlBlgSiraliGetirDosya"
UA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

YAHOO = [   # (sınıf, sembol, ad)
    ("BIST", "THYAO.IS", "THYAO"), ("BIST", "ASELS.IS", "ASELS"),
    ("ABD", "AAPL", "AAPL"), ("ABD", "VOO", "VOO (ETF)"),
    ("DOVIZ", "USDTRY=X", "USD/TRY"), ("DOVIZ", "EURTRY=X", "EUR/TRY"),
    ("ALTIN", "GC=F", "Altın vadeli (GC=F)"), ("GUMUS", "SI=F", "Gümüş vadeli (SI=F)"),
    ("EMTIA", "CL=F", "Petrol (CL=F)"),
]
GOLD_API = [("ALTIN", "XAU", "Altın spot (gold-api)"), ("GUMUS", "XAG", "Gümüş spot (gold-api)")]
BINANCE = ["https://api.binance.com", "https://data-api.binance.vision"]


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


def yahoo_degerlendir(sinif, ad, meta, simdi_sn):
    """Yahoo chart v8 `meta` (uygulama 1d/1d uçları): fiyat + yaş + değişim."""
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
    if acik and yas > ESIK_YAS_DK * 60:
        return sonuc(sinif, ad, "kirmizi", f"seans açık, son fiyat {dk_yazi(yas)} önce")
    d = "" if degisim is None else f", değişim %{degisim * 100:+.1f}"
    return sonuc(sinif, ad, "ok", f"{fiyat:g} · {'seans açık' if acik else 'seans kapalı'}, yaş {dk_yazi(yas)}{d}")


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
    """Gist foy-fonlar.json: [[KOD, Ad, fiyat]] dolu + güncelleme zamanı (updated_at); eşik gist_siniri_saat'ten."""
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
        "maddeler": sonuclar,
    }


def defter_ekle(eski, ozet, en_cok=8):
    """Koşu defteri (`saglik-sonuc/sonuclar.json`): son `en_cok` koşunun kısa kaydı, en yenisi sonda. Aynı koşu kimliği
    iki kez eklenmez (yeniden çalıştırma eskisinin yerini alır). Kule iki koşuyu (sabah + akşam) buradan gösterir."""
    kayit = {k: ozet.get(k) for k in ("zaman", "kosu_no", "kosu_kimligi", "dilim", "tur", "durum", "kule_satiri", "siniflar")}
    kayit["kirmizilar"] = [{"ad": x.get("ad"), "aciklama": x.get("aciklama")} for x in (ozet.get("kirmizilar") or [])[:6]]
    liste = [x for x in (eski if isinstance(eski, list) else []) if isinstance(x, dict)]
    kid = kayit.get("kosu_kimligi")
    if kid:
        liste = [x for x in liste if x.get("kosu_kimligi") != kid]
    liste.append(kayit)
    return liste[-en_cok:]


# ── Ağ (GitHub'da koşar) ──────────────────────────────────────────────────
def getir(url, baslik=None, govde=None, yeniden=1):
    """(durum_kodu, gövde_metni) | (None, hata). Bir kez yeniden dener (5 sn sonra)."""
    son = (None, "bilinmeyen hata")
    for deneme in range(yeniden + 1):
        try:
            istek = urllib.request.Request(url, data=govde, headers=baslik or UA, method="POST" if govde is not None else "GET")
            with urllib.request.urlopen(istek, timeout=ZAMAN_ASIMI) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            son = (e.code, f"HTTP {e.code}")
            if e.code == 429:
                return son
        except Exception as e:  # noqa: BLE001 — ağ hatası kırmızıya dönüşür, betik düşmez
            son = (None, f"{type(e).__name__}: {e}")
        if deneme < yeniden:
            time.sleep(5)
    return son


def json_getir(url, baslik=None):
    kod, metin = getir(url, baslik)
    if kod != 200:
        return kod, None, metin
    try:
        return kod, json.loads(metin), ""
    except ValueError:
        return kod, None, "JSON okunamadı"


def yahoo_kontrol(sinif, sembol, ad, simdi_sn):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sembol}?interval=1d&range=1d&_={int(simdi_sn * 1000)}"
    kod, j, hata = json_getir(url, {"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    if j is None:
        return sonuc(sinif, ad, "kirmizi", f"yanıt yok ({hata or kod})")
    res = (((j.get("chart") or {}).get("result")) or [None])[0]
    return yahoo_degerlendir(sinif, ad, (res or {}).get("meta"), simdi_sn)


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
        for sinif, sembol, ad in GOLD_API:
            kod, j, hata = json_getir(f"https://api.gold-api.com/price/{sembol}")
            sonuclar.append(gold_degerlendir(sinif, ad, j, simdi_sn) if j is not None else sonuc(sinif, ad, "kirmizi", f"yanıt yok ({hata or kod})"))
        # ALTINS1: BIST seansı hafta içi 10:00-18:00 TSİ
        tsi = simdi_utc + timedelta(hours=3)
        bist_acik = 10 <= tsi.hour < 18
        kod, j, hata = json_getir("https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/OneEndeks?endeks=ALTINS1")
        sonuclar.append(isyatirim_degerlendir("BIST", "ALTINS1 (İş Yatırım)", j, bist_acik) if j is not None
                        else sonuc("BIST", "ALTINS1 (İş Yatırım)", "kirmizi", f"yanıt yok ({hata or kod})"))
        kod, metin = getir("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml", {"User-Agent": "Mozilla/5.0"})
        sonuclar.append(ecb_degerlendir("YEDEK", "ECB eurofxref", metin, simdi_utc.date()) if kod == 200
                        else sonuc("YEDEK", "ECB eurofxref", "kirmizi", f"yanıt yok ({metin or kod})"))
    for sembol in ("BTCUSDT", "ETHUSDT"):
        sonuclar.append(binance_kontrol(sembol, simdi_sn * 1000))
    kod, j, hata = json_getir("https://api.gold-api.com/price/BTC")
    sonuclar.append(gold_degerlendir("YEDEK", "gold-api BTC (yedek)", j, simdi_sn) if j is not None
                    else sonuc("YEDEK", "gold-api BTC (yedek)", "kirmizi", f"yanıt yok ({hata or kod})"))
    # fon: Gist içeriği + güncelleme zamanı; eşik güne ve koşu dilimine göre (gist_siniri_saat)
    sinir_saat = gist_siniri_saat(simdi_utc)
    kod, gj, hata = json_getir(f"https://api.github.com/gists/{GIST_ID}", {"User-Agent": "foy-canli-fiyat", "Accept": "application/vnd.github+json"})
    if gj is None:
        sonuclar.append(sonuc("FON", "Gist foy-fonlar.json", "kirmizi", f"Gist okunamadı ({hata or kod})"))
    else:
        dosya = (gj.get("files") or {}).get(GIST_YAT_DOSYA) or {}
        kayitlar = None
        if dosya.get("raw_url"):
            k2, kj, h2 = json_getir(dosya["raw_url"], {"User-Agent": "foy-canli-fiyat"})
            kayitlar = kj
        sonuclar.append(gist_degerlendir("FON", "Gist foy-fonlar.json", kayitlar, gj.get("updated_at"), simdi_sn, sinir_saat))
    # TEFAS: bugünkü YAT listesi (Cmt: Cuma); sabah koşusunda liste henüz yoksa önceki iş günü de kabul (yalnız bir ek istek)
    gun = onceki_is_gunu(simdi_utc.date() + timedelta(days=1)) if simdi_utc.weekday() < 5 else onceki_is_gunu(simdi_utc.date())
    kod, liste = tefas_liste(gun)
    onceki = None
    if kosu_dilimi(simdi_utc) == "sabah" and kod != 429 and (liste is None or len(liste) < 100):
        time.sleep(2)   # TEFAS hız sınırına saygı
        og = onceki_is_gunu(gun)
        k2, l2 = tefas_liste(og)
        onceki = (og.isoformat(), l2)
    sonuclar.append(tefas_degerlendir("FON", f"TEFAS {gun.isoformat()} listesi", kod, liste, onceki))
    return sonuclar


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cikti", default="canli-fiyat-sonuc.json")
    ap.add_argument("--tur", choices=["hafta_ici", "cumartesi"])
    ap.add_argument("--defter-eski", default="", help="önceki sonuclar.json (varsa)")
    ap.add_argument("--defter", default="sonuclar.json", help="koşu defteri çıktısı")
    a = ap.parse_args(argv)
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
