"""TEFAS fon fiyatlarını FÖY'ün Gist'ine ve geçmiş arşivine yazar.

Gist dosyaları (biçim: [[KOD, Ad, fiyat], ...]):
  foy-fonlar.json      yatırım fonları (fonTipi YAT) — her FÖY sürümü okur
  foy-emeklilik.json   emeklilik (BES) fonları (fonTipi EMK) — FÖY 1.7.2'den
                       itibaren okunur (Orçun, 12 Eki 2026: "sürümle birlikte").
                       Ayrı dosya olması bilinçli: yayındaki eski sürüm bu dosyayı
                       hiç okumaz, BES onlarda görünmez.

Hata izolasyonu: EMK çekimi ne olursa olsun YAT akışı eskisi gibi sürer.
EMK alınamazsa dosyası BOŞ liste yazılır — uygulama bayat BES fiyatını
"bugünkü" sanmasın, o gün BES fiyatına hiç dokunmasın.

Son bilineni taşı (1 Ara 2026, Orçun: "aynı durumda olan diğer fonları da
kapsayarak düzeltelim"): Gist her koşuda baştan yazılıyor. Fon sepeti gibi
geç fiyatlanan fonların bugünkü fiyatı 10:10 TSİ koşusunda henüz yok; bu
yüzden sabah Gist'ten düşüp akşam koşusunda geri geliyorlardı (9–30 Kas,
her iş günü 30–107 fon; ARL her gün). Kullanıcı o saatlerde fonu ekleyemiyordu
("Fiyat alınamadı"). Artık: bir önceki Gist'te olup bugünkü TEFAS listesinde
olmayan fon, arşivdeki (gecmis/<KOD>.json) EN SON GERÇEK fiyatıyla Gist'e
yazılır. Sınır: o fiyat en fazla TASIMA_IS_GUNU iş günü eskiyse (kapanan fon
eski fiyatla sonsuza dek kalmasın). Taşınan fiyat arşive YAZILMAZ — arşiv yalnız
TEFAS'ın o güne ait fiyatını tutar. EMK'da aynı kural yalnız EMK çekimi
başarılıysa uygulanır; EMK alınamazsa dosya yine BOŞ yazılır (yukarıdaki kural).

Önceki iş gününün TEFAS listesi de aday (2 Ara 2026, Orçun: "ARL hala eklenmiyor"):
taşıma adayları yalnız önceki Gist'ten seçilince, kural gelmeden ÖNCE Gist'ten
düşmüş bir fon (ARL, 1 Ara sabahı) bir daha hiç aday olamıyordu. Artık aday =
önceki Gist ∪ önceki iş gününün TEFAS listesi; fiyat = arşivdeki son gerçek fiyat
ile önceki iş gününün TEFAS fiyatından YENİ olanı (ikisi de gerçek TEFAS fiyatı).
Önceki gün sorgusu kendi hata kapsamındadır; alınamazsa eski davranış sürer.

Koşum: python update_fon.py          (yazar)
       python update_fon.py --kuru   (gerçek veriyle ölçer, hiçbir yere yazmaz)
Kurallar (ağsız): python -m unittest test_update_fon
"""
import json
import os
import sys
import urllib.request
import urllib.error
from datetime import date, datetime, timedelta

# ── Ayarlar ──────────────────────────────────────────────
GIST_ID           = "a507936dc7a68ae1f9e49c5e4c7e2190"
GIST_FILENAME     = "foy-fonlar.json"
GIST_FILENAME_EMK = "foy-emeklilik.json"
ARSIV_DIZIN = "gecmis"
MAKS_GUN    = 1100   # ~3 yıl. Emniyet supabı: dosya sınırsız büyümesin.
TASIMA_IS_GUNU = 3   # son gerçek fiyat en fazla bu kadar iş günü eskiyse taşınır.


# ── 1. TEFAS'tan fon fiyatlarını çek ─────────────────────
def tefas_cek(fon_tipi, gun):
    body = json.dumps({
        "dil": "TR",
        "fonTipi": fon_tipi,
        "fonKod": None,
        "fonGrup": None,
        "basTarih": gun,
        "bitTarih": gun,
        "fonTurAciklama": None,
        "fonTurKod": None,
        "fonUnvanTip": None,
        "kurucuKod": None,
        "sfonTurKod": None
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://www.tefas.gov.tr/api/funds/fonGnlBlgSiraliGetirDosya",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Referer": f"https://www.tefas.gov.tr/tr/fon-verileri?fundType={fon_tipi}",
            "Origin": "https://www.tefas.gov.tr",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        },
        method="POST"
    )

    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read())
    return data.get("resultList", []) or []


# ── 2. FÖY formatına çevir: [[KOD, Ad, fiyat], ...] ──────
def foy_bicimi(funds):
    return [
        [f["fonKodu"], f["fonUnvan"], round(f["fiyat"], 6)]
        for f in funds
        if f.get("fiyat") and f["fiyat"] > 0
    ]


def emk_ayikla(yat, emk):
    """EMK listesinden YAT'ta da olan kodları çıkarır (uygulama fonu koduyla
    tanır; aynı kod iki fiyat taşıyamaz). 12 Eki 2026 ölçümünde çakışma 0'dı.
    Döner: (temiz_emk, cakisan_kodlar)."""
    yat_kodlari = {s[0] for s in yat}
    cakisan = sorted(s[0] for s in emk if s[0] in yat_kodlari)
    return [s for s in emk if s[0] not in yat_kodlari], cakisan


def gist_dosyalari(yat, emk):
    """Gist'e yazılacak dosyalar. YAT eskisi gibi her koşulda yazılır.
    emk None (çekilemedi) ya da boşsa EMK dosyası BOŞ liste olur."""
    paket = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    return {
        GIST_FILENAME:     {"content": paket(yat)},
        GIST_FILENAME_EMK: {"content": paket(emk or [])},
    }


# ── 2b. Son bilineni taşı ────────────────────────────────
def is_gunu_farki(eski, yeni):
    """eski'den yeni'ye kaç iş günü (Pzt–Cum) geçti: (eski, yeni] aralığı.
    Resmî tatiller sayılmaz → tatil çevresinde pencere kısalır (temkinli yön)."""
    a, b = date.fromisoformat(eski), date.fromisoformat(yeni)
    n = 0
    while a < b:
        a += timedelta(days=1)
        if a.weekday() < 5:
            n += 1
    return n


def arsiv_son_fiyat(kod, dizin=ARSIV_DIZIN):
    """Arşivdeki en son gerçek gün fiyatı: (gün, fiyat) ya da None."""
    yol = os.path.join(dizin, f"{kod}.json")
    try:
        with open(yol, encoding="utf-8") as f:
            gunler = (json.load(f) or {}).get("daily", {}) or {}
    except Exception:
        return None
    gecerli = {g: v for g, v in gunler.items() if isinstance(v, (int, float)) and v > 0}
    if not gecerli:
        return None
    gun = max(gecerli)
    return gun, gecerli[gun]


def son_bilineni_tasi(bugunku, onceki, bugun_anahtar, haric=(), dizin=ARSIV_DIZIN, dun_fiyat=None):
    """Aday listesinde (önceki Gist ∪ önceki iş günü TEFAS) olup bugünkü listede
    olmayan fonları son gerçek fiyatla döndürür (ad aday listesinden). Son gerçek
    fiyat = arşivdeki son gün ile dun_fiyat'taki {kod: (gün, fiyat)} arasından YENİ
    olan. haric: başka dosyada bugün yer alan kodlar (aynı kod iki dosyada olmasın).
    Döner: (tasinan, sure_dolan_kodlar)."""
    var = {s[0] for s in bugunku} | set(haric)
    tasinan, sure_dolan = [], []
    for satir in onceki or []:
        kod, ad = satir[0], satir[1]
        if kod in var:
            continue
        son = arsiv_son_fiyat(kod, dizin)
        dun = (dun_fiyat or {}).get(kod)
        if dun and dun[1] and dun[1] > 0 and (son is None or dun[0] > son[0]):
            son = dun
        if son is None or son[0] > bugun_anahtar \
                or is_gunu_farki(son[0], bugun_anahtar) > TASIMA_IS_GUNU:
            sure_dolan.append(kod)
            continue
        tasinan.append([kod, ad, son[1]])
        var.add(kod)
    return tasinan, sure_dolan


def aday_listesi(onceki_gist, dun_tefas):
    """Taşıma adayları: önceki Gist, sonra önceki iş gününün TEFAS listesinde olup
    önceki Gist'te olmayanlar (sıra korunur, kod tekrarı yok)."""
    gorulen, sonuc = set(), []
    for satir in list(onceki_gist or []) + list(dun_tefas or []):
        if satir[0] in gorulen:
            continue
        gorulen.add(satir[0])
        sonuc.append(satir)
    return sonuc


def dun_tefas(fon_tipi, today):
    """Önceki iş gününün TEFAS listesi ve {kod: (YYYY-MM-DD, fiyat)}; alınamazsa ([], {})."""
    try:
        dun = onceki_is_gunu(today)
        liste = foy_bicimi(tefas_cek(fon_tipi, dun))
        anahtar = datetime.strptime(dun, "%Y%m%d").strftime("%Y-%m-%d")
        print(f"ÖNCEKİ İŞ GÜNÜ {fon_tipi} ({anahtar}): {len(liste)} fon (taşıma adayı)")
        return liste, {s[0]: (anahtar, s[2]) for s in liste}
    except Exception as e:
        print(f"UYARI — önceki iş günü {fon_tipi} alınamadı (yalnız önceki Gist aday): {e}")
        return [], {}


def gist_oku():
    """Şu anki Gist içeriği {dosya: [[KOD, Ad, fiyat], ...]} — yalnız OKUR.
    Okunamazsa None (taşıma o koşuda yapılmaz; eski davranış)."""
    basliklar = {"Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"}
    if os.environ.get("GIST_TOKEN"):
        basliklar["Authorization"] = f"Bearer {os.environ['GIST_TOKEN']}"
    req = urllib.request.Request(f"https://api.github.com/gists/{GIST_ID}", headers=basliklar)
    with urllib.request.urlopen(req, timeout=15) as r:
        dosyalar = json.loads(r.read()).get("files", {}) or {}
    sonuc = {}
    for ad in (GIST_FILENAME, GIST_FILENAME_EMK):
        d = dosyalar.get(ad)
        if not d:
            sonuc[ad] = []
            continue
        icerik = d.get("content", "")
        if d.get("truncated"):
            with urllib.request.urlopen(d["raw_url"], timeout=15) as r:
                icerik = r.read().decode("utf-8")
        sonuc[ad] = json.loads(icerik or "[]")
    return sonuc


def onceki_is_gunu(gun):
    g = datetime.strptime(gun, "%Y%m%d").date() - timedelta(days=1)
    while g.weekday() >= 5:
        g -= timedelta(days=1)
    return g.strftime("%Y%m%d")


# ── 3. Gist'i güncelle ───────────────────────────────────
def gist_yaz(dosyalar):
    gist_body = json.dumps({"files": dosyalar}).encode("utf-8")
    gist_req = urllib.request.Request(
        f"https://api.github.com/gists/{GIST_ID}",
        data=gist_body,
        headers={
            "Authorization": f"Bearer {os.environ['GIST_TOKEN']}",
            "Content-Type": "application/json",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="PATCH"
    )
    with urllib.request.urlopen(gist_req, timeout=15) as r:
        print(f"Gist güncellendi! Status: {r.status}")


# ── 4. Bugünü GEÇMİŞ ARŞİVİNE ekle ───────────────────────
# Sözleşme: FOY-FINANSAL-DAVRANIS-SOZLESMESI.md · K6.4–K6.7
#
# NEDEN: TEFAS fonlarının geçmiş NAV'ı hiçbir yerden çekilmiyordu. Grafik
# motoru fiyatı olmayan günler için "son bilineni taşı" kuralını uyguluyor;
# fonun elindeki tek fiyat BUGÜNKÜ fiyat olduğu için geçmişteki her gün
# bugünün fiyatıyla değerleniyordu (30 Tem 2026'da sahada gözlendi).
# Bugünden itibaren kendi arşivimizi biriktiriyoruz: kaynak bir gün şemasını
# değiştirse bile elimizdeki geçmiş etkilenmez. EMK fonları da aynı biçimde,
# kod başına dosya (1.7.2'den önceki sürümler bu dosyaları istemez).
def arsive_yaz(satirlar, bugun_anahtar, simdi, dizin=ARSIV_DIZIN):
    os.makedirs(dizin, exist_ok=True)
    yazilan = 0
    for kod, _ad, fiyat in satirlar:
        yol = os.path.join(dizin, f"{kod}.json")

        gunler = {}
        if os.path.exists(yol):
            try:
                with open(yol, encoding="utf-8") as f:
                    gunler = (json.load(f) or {}).get("daily", {}) or {}
            except Exception:
                # Bozuk dosya backfill'i durdurmaz; o fon bugünden yeniden başlar.
                gunler = {}

        gunler[bugun_anahtar] = fiyat
        sirali = dict(sorted(gunler.items()))
        if len(sirali) > MAKS_GUN:
            sirali = dict(list(sirali.items())[-MAKS_GUN:])

        with open(yol, "w", encoding="utf-8") as f:
            json.dump({
                "kod": kod,
                # K6.7 — kapsamı verinin KENDİSİ ilan eder, tip değil.
                "historyFrom": next(iter(sirali)),
                "updatedAt": simdi,
                "daily": sirali,
            }, f, ensure_ascii=False, separators=(",", ":"))
        yazilan += 1
    return yazilan


def kuru_onceki_gun_tanisi(today, yat, yat_gist, onceki=None):
    """Yalnız KURU: önceki iş gününü de sorgulamak arşive ek bir şey getirir mi?
    Ayrıca SABAH BENZETİMİ: şu anki Gist (son koşunun bugünkü listesi) "bugün",
    TEFAS'ın önceki iş günü listesi "önceki Gist" sayılır — gün içinde geç
    fonlar fiyatlandıktan sonra da sabah koşusu gerçek veriyle yeniden oynanır."""
    try:
        dun = onceki_is_gunu(today)
        dun_yat = foy_bicimi(tefas_cek("YAT", dun))
        bugun = {s[0] for s in yat}
        gist = {s[0] for s in yat_gist}
        ek = [s[0] for s in dun_yat if s[0] not in bugun]
        arsivsiz = [k for k in ek if arsiv_son_fiyat(k) is None]
        disarida = [k for k in ek if k not in gist]
        print(f"KURU TANI — {dun} YAT: {len(dun_yat)} fon; bugün olmayan {len(ek)}; "
              f"bunlardan arşivde hiç olmayan {len(arsivsiz)}; taşımaya rağmen Gist dışında {len(disarida)}")
        if disarida:
            print("  Gist dışında kalanlar: " + " ".join(disarida))
        if onceki is not None:
            sabah = onceki[GIST_FILENAME]
            bugun_anahtar = datetime.strptime(today, "%Y%m%d").strftime("%Y-%m-%d")
            tas, dolan = son_bilineni_tasi(sabah, dun_yat, bugun_anahtar)
            kodlar = {s[0] for s in sabah + tas}
            print(f"KURU SABAH BENZETİMİ — son Gist YAT {len(sabah)} fon + taşınan {len(tas)}"
                  f" = {len(sabah) + len(tas)} (düşen {len(dolan)}); ARL: "
                  f"{'EVET' if 'ARL' in kodlar else 'HAYIR'}")
            for s in tas:
                if s[0] == "ARL":
                    print(f"  ARL satırı: {s}")
            if tas:
                print("  taşınan: " + " ".join(s[0] for s in tas))
            if dolan:
                print("  düşen: " + " ".join(dolan))
    except Exception as e:
        print(f"KURU TANI — önceki iş günü sorgulanamadı: {e}")


def main(kuru=False):
    today = datetime.now().strftime("%Y%m%d")

    # YAT: eskisi gibi — hata işi kırmızıya çevirir, Gist'e dokunulmaz.
    yat = foy_bicimi(tefas_cek("YAT", today))
    print(f"TEFAS YAT: geçerli fon sayısı {len(yat)}")

    # EMK: ayrı hata kapsamı. Ne olursa olsun YAT akışı sürer.
    emk = None
    try:
        emk = foy_bicimi(tefas_cek("EMK", today))
        emk, cakisan = emk_ayikla(yat, emk)
        if cakisan:
            print(f"UYARI — YAT ile aynı kodlu EMK fonu çıkarıldı: {cakisan}")
        print(f"TEFAS EMK: geçerli fon sayısı {len(emk)}")
    except Exception as e:
        print(f"UYARI — EMK (BES) fonları alınamadı, dosyası boş yazılacak (YAT etkilenmedi): {e}")
        emk = None

    bugun_anahtar = datetime.now().strftime("%Y-%m-%d")
    # Son bilineni taşı — kendi hata kapsamında; bozulursa eski davranış sürer.
    yat_gist, emk_gist, onceki = yat, emk, None
    try:
        onceki = gist_oku()
        dun_yat, dun_yat_fiyat = dun_tefas("YAT", today)
        yat_tas, yat_dolan = son_bilineni_tasi(
            yat, aday_listesi(onceki[GIST_FILENAME], dun_yat), bugun_anahtar,
            haric={s[0] for s in emk or []}, dun_fiyat=dun_yat_fiyat)
        yat_gist = yat + yat_tas
        print(f"TAŞIMA YAT: {len(yat_tas)} fon son gerçek fiyatıyla taşındı; "
              f"{len(yat_dolan)} fon {TASIMA_IS_GUNU} iş günü sınırını aştı/arşivde yok")
        if yat_tas:
            print("  taşınan YAT: " + " ".join(s[0] for s in yat_tas))
        if yat_dolan:
            print("  düşen YAT: " + " ".join(yat_dolan))
        # EMK alınamadıysa (None) taşıma YOK: dosya boş yazılır (başlıktaki kural).
        if emk is not None:
            dun_emk, dun_emk_fiyat = dun_tefas("EMK", today)
            emk_tas, emk_dolan = son_bilineni_tasi(
                emk, aday_listesi(onceki[GIST_FILENAME_EMK], dun_emk), bugun_anahtar,
                haric={s[0] for s in yat_gist}, dun_fiyat=dun_emk_fiyat)
            emk_gist = emk + emk_tas
            print(f"TAŞIMA EMK: {len(emk_tas)} fon taşındı; {len(emk_dolan)} fon düştü")
            if emk_tas:
                print("  taşınan EMK: " + " ".join(s[0] for s in emk_tas))
        emk_gist, cakisan = emk_ayikla(yat_gist, emk_gist) if emk_gist else (emk_gist, [])
        if cakisan:
            print(f"UYARI — taşıma sonrası çakışan EMK kodu çıkarıldı: {cakisan}")
    except Exception as e:
        yat_gist, emk_gist = yat, emk
        print(f"UYARI — son bilineni taşıma yapılamadı (yalnız bugünkü fiyatlar yazılacak): {e}")

    dosyalar = gist_dosyalari(yat_gist, emk_gist)
    if kuru:
        for ad, d in dosyalar.items():
            print(f"KURU — {ad}: {len(json.loads(d['content']))} fon, {len(d['content'])} bayt (yazılmadı)")
        tasindi = {s[0] for s in yat_gist[len(yat):]}
        print(f"KURU — ARL Gist listesinde: {'EVET' if any(s[0] == 'ARL' for s in yat_gist) else 'HAYIR'}"
              f" (bugünkü TEFAS'ta: {'EVET' if any(s[0] == 'ARL' for s in yat) else 'HAYIR'},"
              f" taşınan: {'EVET' if 'ARL' in tasindi else 'HAYIR'})")
        kuru_onceki_gun_tanisi(today, yat, yat_gist, onceki)
        print("KURU — Gist ve arşiv yazılmadı.")
        return

    gist_yaz(dosyalar)

    # ⚠️ İZOLASYON: Bu adım Gist'ten SONRA ve AYRI hata kapsamında çalışır.
    # Arşiv yazımı bozulsa bile günlük fiyatlar Gist'e yazılmış olur; kullanıcının
    # bugünkü portföyü hiçbir koşulda etkilenmez.
    try:
        simdi = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        # Yalnız TEFAS'ın BUGÜNKÜ fiyatları; taşınan satırlar arşive girmez.
        yazilan = arsive_yaz(yat + (emk or []), bugun_anahtar, simdi)
        print(f"Geçmiş arşivi güncellendi: {yazilan} fon → {ARSIV_DIZIN}/")
    except Exception as e:
        # Bilinçli olarak yutulur: günlük fiyat akışı bundan ETKİLENMEMELİ.
        print(f"UYARI — geçmiş arşivi güncellenemedi (günlük fiyatlar etkilenmedi): {e}")

    print("Tamamlandı.")


if __name__ == "__main__":
    main(kuru="--kuru" in sys.argv)
