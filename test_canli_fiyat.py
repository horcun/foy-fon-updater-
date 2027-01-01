"""canli_fiyat.py kural testleri — ağsız (python -m unittest test_canli_fiyat)."""
import contextlib
import io
import json
import subprocess
import tempfile
import time
import unittest
import urllib.error
from datetime import date, datetime, timezone
from email.message import Message
from unittest import mock

import canli_fiyat as cf

SIMDI = 1_800_000_000  # sabit "şimdi" (epoch sn)


def meta(fiyat=100.0, onceki=99.0, yas=60, acik=True):
    """Yahoo meta: seans açık/kapalı + son işlem yaşı (sn)."""
    bas, bit = (SIMDI - 3600, SIMDI + 3600) if acik else (SIMDI + 7200, SIMDI + 9000)
    return {"regularMarketPrice": fiyat, "chartPreviousClose": onceki, "regularMarketTime": SIMDI - yas,
            "currentTradingPeriod": {"regular": {"start": bas, "end": bit}}}


class YahooKurallari(unittest.TestCase):
    def test_saglikli_yesil(self):
        self.assertEqual(cf.yahoo_degerlendir("BIST", "THYAO", meta(), SIMDI)["durum"], "ok")

    def test_fiyat_yok_kirmizi(self):
        self.assertEqual(cf.yahoo_degerlendir("BIST", "X", {}, SIMDI)["durum"], "kirmizi")
        self.assertEqual(cf.yahoo_degerlendir("BIST", "X", None, SIMDI)["durum"], "kirmizi")
        self.assertEqual(cf.yahoo_degerlendir("BIST", "X", meta(fiyat=0), SIMDI)["durum"], "kirmizi")
        self.assertEqual(cf.yahoo_degerlendir("BIST", "X", meta(fiyat=True), SIMDI)["durum"], "kirmizi")

    def test_seans_aciksa_31_dk_kirmizi(self):
        self.assertEqual(cf.yahoo_degerlendir("ABD", "AAPL", meta(yas=31 * 60), SIMDI)["durum"], "kirmizi")
        self.assertEqual(cf.yahoo_degerlendir("ABD", "AAPL", meta(yas=29 * 60), SIMDI)["durum"], "ok")

    def test_seans_kapaliysa_eski_fiyat_normal(self):
        self.assertEqual(cf.yahoo_degerlendir("ABD", "AAPL", meta(yas=20 * 3600, acik=False), SIMDI)["durum"], "ok")

    def test_degisim_siniri(self):
        self.assertEqual(cf.yahoo_degerlendir("ABD", "AAPL", meta(fiyat=116, onceki=100), SIMDI)["durum"], "kirmizi")
        self.assertEqual(cf.yahoo_degerlendir("ABD", "AAPL", meta(fiyat=84, onceki=100), SIMDI)["durum"], "kirmizi")
        self.assertEqual(cf.yahoo_degerlendir("ABD", "AAPL", meta(fiyat=114, onceki=100), SIMDI)["durum"], "ok")

    def test_onceki_kapanis_yoksa_degisim_atlanir(self):
        m = meta()
        del m["chartPreviousClose"]
        self.assertEqual(cf.yahoo_degerlendir("ABD", "AAPL", m, SIMDI)["durum"], "ok")

    def test_zaman_yoksa_kirmizi(self):
        m = meta()
        del m["regularMarketTime"]
        self.assertEqual(cf.yahoo_degerlendir("ABD", "AAPL", m, SIMDI)["durum"], "kirmizi")


class BinanceKurallari(unittest.TestCase):
    def uc(self, fiyat=100.0, yas_sn=10):
        return {"durum": "ok", "fiyat": fiyat, "kapanis_ms": SIMDI * 1000 - yas_sn * 1000}

    def test_iki_uc_saglam(self):
        d, _ = cf.binance_degerlendir({"a": self.uc(), "b": self.uc()}, SIMDI * 1000)
        self.assertEqual(d, "ok")

    def test_bir_uc_dusmus_yesil(self):
        d, a = cf.binance_degerlendir({"a": {"durum": "hata", "hata": "HTTP 451"}, "b": self.uc()}, SIMDI * 1000)
        self.assertEqual(d, "ok")
        self.assertIn("HTTP 451", a)

    def test_iki_uc_dusmus_kirmizi(self):
        h = {"durum": "hata", "hata": "zaman aşımı"}
        d, _ = cf.binance_degerlendir({"a": h, "b": h}, SIMDI * 1000)
        self.assertEqual(d, "kirmizi")

    def test_eski_kripto_kirmizi(self):
        d, _ = cf.binance_degerlendir({"a": self.uc(yas_sn=45 * 60), "b": self.uc(yas_sn=45 * 60)}, SIMDI * 1000)
        self.assertEqual(d, "kirmizi")

    def test_sifir_fiyat_saglam_sayilmaz(self):
        d, _ = cf.binance_degerlendir({"a": self.uc(fiyat=0), "b": self.uc(fiyat=0)}, SIMDI * 1000)
        self.assertEqual(d, "kirmizi")


class DigerKaynaklar(unittest.TestCase):
    def test_gold_api(self):
        iso = datetime.fromtimestamp(SIMDI - 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(cf.gold_degerlendir("ALTIN", "XAU", {"price": 2300.5, "updatedAt": iso}, SIMDI)["durum"], "ok")
        eski = datetime.fromtimestamp(SIMDI - 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(cf.gold_degerlendir("ALTIN", "XAU", {"price": 2300.5, "updatedAt": eski}, SIMDI)["durum"], "kirmizi")
        self.assertEqual(cf.gold_degerlendir("ALTIN", "XAU", {"price": 0}, SIMDI)["durum"], "kirmizi")
        self.assertEqual(cf.gold_degerlendir("ALTIN", "XAU", None, SIMDI)["durum"], "kirmizi")

    def test_isyatirim(self):
        self.assertEqual(cf.isyatirim_degerlendir("BIST", "ALTINS1", [{"last": 105, "dayClose": 100}], True)["durum"], "ok")
        self.assertEqual(cf.isyatirim_degerlendir("BIST", "ALTINS1", [{"last": 0, "dayClose": 100}], True)["durum"], "kirmizi")
        self.assertEqual(cf.isyatirim_degerlendir("BIST", "ALTINS1", [{"last": 0, "dayClose": 100}], False)["durum"], "ok")
        self.assertEqual(cf.isyatirim_degerlendir("BIST", "ALTINS1", [{"last": 130, "dayClose": 100}], True)["durum"], "kirmizi")
        self.assertEqual(cf.isyatirim_degerlendir("BIST", "ALTINS1", [], True)["durum"], "kirmizi")
        self.assertEqual(cf.isyatirim_degerlendir("BIST", "ALTINS1", None, True)["durum"], "kirmizi")

    XML = ('<gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01" '
           'xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref"><Cube><Cube time="2026-12-03">'
           '<Cube currency="USD" rate="1.05"/><Cube currency="TRY" rate="36.5"/></Cube></Cube></gesmes:Envelope>')

    def test_ecb(self):
        self.assertEqual(cf.ecb_degerlendir("YEDEK", "ECB", self.XML, date(2026, 12, 3))["durum"], "ok")
        self.assertEqual(cf.ecb_degerlendir("YEDEK", "ECB", self.XML, date(2026, 12, 8))["durum"], "ok")      # 5 gün
        self.assertEqual(cf.ecb_degerlendir("YEDEK", "ECB", self.XML, date(2026, 12, 12))["durum"], "kirmizi")
        self.assertEqual(cf.ecb_degerlendir("YEDEK", "ECB", "bozuk", date(2026, 12, 3))["durum"], "kirmizi")
        self.assertEqual(cf.ecb_degerlendir("YEDEK", "ECB", self.XML.replace('currency="TRY"', 'currency="XXX"'), date(2026, 12, 3))["durum"], "kirmizi")

    def test_gist(self):
        liste = [[f"K{i}", "Ad", 1.5] for i in range(300)]
        taze = datetime.fromtimestamp(SIMDI - 3 * 3600, timezone.utc).isoformat()
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", liste, taze, SIMDI, 30)["durum"], "ok")
        eski = datetime.fromtimestamp(SIMDI - 40 * 3600, timezone.utc).isoformat()
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", liste, eski, SIMDI, 30)["durum"], "kirmizi")
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", liste, eski, SIMDI, 54)["durum"], "ok")   # Cumartesi eşiği 54 sa
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", [], taze, SIMDI, 30)["durum"], "kirmizi")
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", None, taze, SIMDI, 30)["durum"], "kirmizi")
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", liste, None, SIMDI, 30)["durum"], "kirmizi")
        sifirli = [[f"K{i}", "Ad", 0] for i in range(300)]
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", sifirli, taze, SIMDI, 30)["durum"], "kirmizi")

    def test_tefas(self):
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 200, [1] * 500)["durum"], "ok")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 200, [1] * 10)["durum"], "kirmizi")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 200, None)["durum"], "kirmizi")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", None, None)["durum"], "kirmizi")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 429, None)["durum"], "atla")   # hız sınırı kırmızı sayılmaz


class GistOkuma(unittest.TestCase):
    """30 Ara 2026: api.github.com paylaşılan IP'de 403 verdi → önce git, olmazsa raw, ikisi de düşerse kırmızı."""
    LISTE = [[f"K{i}", "Ad", 1.5] for i in range(300)]

    def kos(self, git, raw=None):
        cikti, cagri = io.StringIO(), []

        def sahte_raw(url, baslik=None, iz=None):
            cagri.append(url)
            kod, liste, hata = raw
            iz.update(kod=kod, basliklar={"retry-after": "60"}, govde="mesaj metni" if hata else "")
            return raw
        with mock.patch.object(cf, "gist_git", lambda: git), mock.patch.object(cf, "json_getir", sahte_raw), \
                contextlib.redirect_stdout(cikti):
            return cf.gist_kontrol(SIMDI, 30), cagri, cikti.getvalue()

    def test_git_saglamsa_raw_istenmez(self):
        s, cagri, _ = self.kos((self.LISTE, SIMDI - 3600, ""))
        self.assertEqual((s["durum"], cagri), ("ok", []))
        self.assertIn("1.0 sa", s["aciklama"])

    def test_git_bayat_ya_da_bos_kirmizi(self):
        self.assertEqual(self.kos((self.LISTE, SIMDI - 31 * 3600, ""))[0]["durum"], "kirmizi")
        self.assertEqual(self.kos(([], SIMDI, ""))[0]["durum"], "kirmizi")

    def test_git_duserse_raw_belirsiz(self):
        s, cagri, cikti = self.kos((None, None, "fatal: 403"), (200, self.LISTE, ""))
        self.assertEqual((s["durum"], cagri), ("atla", [cf.GIST_RAW]))
        self.assertIn("yaşı ölçülemedi", s["aciklama"])
        self.assertIn("fatal: 403", cikti)

    def test_ikisi_de_duserse_kirmizi_ve_teshis(self):
        s, _, cikti = self.kos((None, None, "fatal: 403"), (403, None, "HTTP 403"))
        self.assertEqual(s["durum"], "kirmizi")
        self.assertIn("HTTP 403 · retry-after=60 · mesaj=mesaj metni", cikti)
        self.assertEqual(self.kos((None, None, "x"), (200, [], ""))[0]["durum"], "kirmizi")   # raw boş

    def test_gist_git_gercek_depo(self):
        with tempfile.TemporaryDirectory() as k:
            g = lambda *a: subprocess.run(["git", "-C", k, "-c", "user.name=t", "-c", "user.email=t@example.com",
                                           "-c", "commit.gpgsign=false", *a], check=True, capture_output=True)
            g("init", "-q")
            with open(f"{k}/{cf.GIST_YAT_DOSYA}", "w", encoding="utf-8") as f:
                json.dump(self.LISTE, f)
            g("add", ".")
            g("commit", "-q", "-m", "x")
            with mock.patch.object(cf, "GIST_GIT", f"file://{k}"):
                liste, yazim, hata = cf.gist_git()
        self.assertEqual((liste, hata), (self.LISTE, ""))
        self.assertLess(abs(time.time() - yazim), 60)
        with mock.patch.object(cf, "GIST_GIT", "file:///olmayan/depo"):
            liste, yazim, hata = cf.gist_git()
        self.assertEqual((liste, yazim), (None, None))
        self.assertTrue(hata)

    def test_getir_iz_403_basliklari(self):
        h = Message()
        h["X-RateLimit-Remaining"] = "0"
        e = urllib.error.HTTPError("u", 429, "h", h, io.BytesIO(b"sinir doldu"))
        iz = {}
        with mock.patch.object(cf.urllib.request, "urlopen", side_effect=e):
            self.assertEqual(cf.getir("https://example.com", iz=iz)[0], 429)
        self.assertEqual(cf.iz_yazisi(iz), "HTTP 429 · x-ratelimit-remaining=0 · mesaj=sinir doldu")


class SabahKurallari(unittest.TestCase):
    """11:15 TSİ (08:15Z) koşusu: ABD kapalı, TEFAS bugünkü liste henüz yoksa önceki gün, Gist eşiği güne göre."""

    def test_dilim(self):
        self.assertEqual(cf.kosu_dilimi(datetime(2026, 12, 4, 8, 15, tzinfo=timezone.utc)), "sabah")
        self.assertEqual(cf.kosu_dilimi(datetime(2026, 12, 4, 14, 45, tzinfo=timezone.utc)), "aksam")
        self.assertEqual(cf.kosu_dilimi(datetime(2026, 12, 4, 11, 59, tzinfo=timezone.utc)), "sabah")

    def test_abd_sabah_kapali_kirmizi_degil(self):
        # ABD seansı 08:15Z'de kapalı; son işlem 14 saat önce → yeşil, değişim makul
        self.assertEqual(cf.yahoo_degerlendir("ABD", "AAPL", meta(yas=14 * 3600, acik=False), SIMDI)["durum"], "ok")

    def test_gist_siniri(self):
        d = lambda y, m, g, h: datetime(y, m, g, h, 15, tzinfo=timezone.utc)
        self.assertEqual(cf.gist_siniri_saat(d(2026, 12, 3, 8)), 30)    # Perşembe sabah
        self.assertEqual(cf.gist_siniri_saat(d(2026, 12, 7, 8)), 80)    # Pazartesi sabah: Cuma verisi normal
        self.assertEqual(cf.gist_siniri_saat(d(2026, 12, 7, 14)), 30)   # Pazartesi akşam: güncelleme olmalı
        self.assertEqual(cf.gist_siniri_saat(d(2026, 12, 5, 14)), 54)   # Cumartesi
        self.assertEqual(cf.gist_siniri_saat(d(2026, 12, 5, 8)), 54)

    def test_tefas_sabah_onceki_gun(self):
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 200, [], ("2026-12-02", [1] * 300))["durum"], "ok")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 200, None, ("2026-12-02", [1] * 300))["durum"], "ok")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 200, [], ("2026-12-02", []))["durum"], "kirmizi")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 200, [], None)["durum"], "kirmizi")          # akşam: önceki gün kabul edilmez
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 200, [1] * 300, None)["durum"], "ok")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 429, None, ("2026-12-02", [1] * 300))["durum"], "atla")


class Defter(unittest.TestCase):
    def ozet(self, kid, durum="yesil", dilim="sabah"):
        return {"zaman": "2026-12-04T08:15:00Z", "kosu_no": "9", "kosu_kimligi": kid, "dilim": dilim, "tur": "hafta_ici", "durum": durum,
                "kule_satiri": "Canlı fiyat ✓ 11:15", "siniflar": {"BIST": "✓"}, "kirmizilar": [{"ad": "A", "aciklama": "b", "ek": 1}] * 9}

    def test_ekle_ve_sinirla(self):
        d = []
        for i in range(12):
            d = cf.defter_ekle(d, self.ozet(str(i)))
        self.assertEqual(len(d), 8)
        self.assertEqual(d[-1]["kosu_kimligi"], "11")
        self.assertEqual(len(d[-1]["kirmizilar"]), 6)
        self.assertNotIn("ek", d[-1]["kirmizilar"][0])

    def test_ayni_kosu_iki_kez_eklenmez(self):
        d = cf.defter_ekle([], self.ozet("1"))
        d = cf.defter_ekle(d, self.ozet("1", durum="kirmizi"))
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["durum"], "kirmizi")

    def test_bozuk_eski_defter(self):
        self.assertEqual(len(cf.defter_ekle("bozuk", self.ozet("1"))), 1)
        self.assertEqual(len(cf.defter_ekle([1, None, {"kosu_kimligi": "0"}], self.ozet("1"))), 2)


class TurVeOzet(unittest.TestCase):
    def test_tur(self):
        self.assertEqual(cf.tur_belirle(datetime(2026, 12, 3, 14, 45, tzinfo=timezone.utc)), "hafta_ici")   # Perşembe
        self.assertEqual(cf.tur_belirle(datetime(2026, 12, 5, 14, 45, tzinfo=timezone.utc)), "cumartesi")
        self.assertEqual(cf.tur_belirle(datetime(2026, 12, 6, 14, 45, tzinfo=timezone.utc)), "cumartesi")

    def test_onceki_is_gunu(self):
        self.assertEqual(cf.onceki_is_gunu(date(2026, 12, 7)), date(2026, 12, 4))   # Pzt → Cuma
        self.assertEqual(cf.onceki_is_gunu(date(2026, 12, 4)), date(2026, 12, 3))

    def test_ozet_yesil_ve_kirmizi(self):
        simdi = datetime(2026, 12, 3, 14, 45, 10, tzinfo=timezone.utc)
        yesil = cf.ozet_kur([cf.sonuc("BIST", "THYAO", "ok", "x")], simdi, "hafta_ici")
        self.assertEqual(yesil["durum"], "yesil")
        self.assertEqual(yesil["kule_satiri"], "Canlı fiyat ✓ 17:45")   # TSİ = UTC+3
        kirmizi = cf.ozet_kur([cf.sonuc("BIST", "THYAO", "kirmizi", "fiyat gelmedi"), cf.sonuc("FON", "T", "atla", "429")], simdi, "hafta_ici")
        self.assertEqual(kirmizi["durum"], "kirmizi")
        self.assertTrue(kirmizi["kule_satiri"].startswith("Canlı fiyat ✗ 17:45"))
        self.assertEqual(len(kirmizi["kirmizilar"]), 1)
        self.assertEqual(len(kirmizi["belirsiz"]), 1)

    def test_sinif_ozeti(self):
        sonuclar = [cf.sonuc("BIST", "A", "ok", "x"), cf.sonuc("BIST", "B", "kirmizi", "y"), cf.sonuc("FON", "C", "atla", "429"),
                    cf.sonuc("KRIPTO", "D", "ok", "z"), cf.sonuc("DOVIZ", "E", "ok", "z")]
        self.assertEqual(cf.sinif_ozeti(sonuclar), {"BIST": "✗", "Fon": "?", "Kripto": "✓", "Döviz": "✓"})
        ozet = cf.ozet_kur(sonuclar, datetime(2026, 12, 3, 14, 45, tzinfo=timezone.utc), "hafta_ici")
        self.assertEqual(ozet["siniflar"]["BIST"], "✗")
        self.assertIn("kosu_no", ozet)

    def test_belirsiz_tek_basina_kirmizi_degil(self):
        simdi = datetime(2026, 12, 3, 14, 45, tzinfo=timezone.utc)
        self.assertEqual(cf.ozet_kur([cf.sonuc("FON", "T", "atla", "429")], simdi, "hafta_ici")["durum"], "yesil")

    def test_binance_adresinde_zaman_damgasi_parametresi_yok(self):
        import inspect
        kaynak = inspect.getsource(cf.binance_kontrol)
        self.assertNotIn("_=", kaynak)   # CLAUDE.md §4: Binance'e _=${Date.now()} YASAK (-1104)


# ── ABD günlük değişim gösterilebilir mi (24 Ara 2026) ─────────────────────────────────────────
def _et_ms(gun, saat, dk=0):
    return int(datetime(2026, 12, gun, saat + 5, dk, tzinfo=timezone.utc).timestamp() * 1000)   # Aralık: ET = UTC−5


def _gunluk(barlar, meta_fiyat=None, meta_gun=None):
    """barlar: [(gün, kapanış|None)] → bar zamanı o gün 09:30 ET (Yahoo 1d barı gibi)."""
    ts = [_et_ms(g, 9, 30) // 1000 for g, _ in barlar]
    res = {"meta": {}, "timestamp": ts, "indicators": {"quote": [{"close": [c for _, c in barlar]}]}}
    if meta_fiyat is not None:
        res["meta"] = {"regularMarketPrice": meta_fiyat, "regularMarketTime": _et_ms(meta_gun, 16) // 1000}
    return res


def _saatlik(gun_kapanis):
    ts, cl = [], []
    for g, c in gun_kapanis:
        for s in range(9, 16):
            ts.append(_et_ms(g, s, 30) // 1000)
            cl.append(c)
    return {"meta": {}, "timestamp": ts, "indicators": {"quote": [{"close": cl}]}}


class AbdGunlukDegisim(unittest.TestCase):
    def test_takvim_uygulamayla_ayni(self):
        self.assertIn("2026-12-25", cf.ABD_TATIL[2026])
        self.assertIn("2027-03-26", cf.ABD_TATIL[2027])
        self.assertEqual(len(cf.ABD_TATIL[2026]), 10)
        self.assertEqual(len(cf.ABD_TATIL[2027]), 10)
        self.assertEqual(cf.abd_onceki_islem_gunu("2026-12-28"), "2026-12-24")   # 25 tatil, hafta sonu atlanır
        self.assertEqual(cf.abd_onceki_islem_gunu("2026-01-02"), "2025-12-31") if 2025 in cf.ABD_TATIL else \
            self.assertIsNone(cf.abd_onceki_islem_gunu("2026-01-02"))   # 2025 takvimi uygulamada yok → bilinmiyor

    def test_seans_ve_beklenen(self):
        self.assertEqual(cf.abd_beklenen(_et_ms(23, 10, 44))[:2], ("open", "2026-12-22"))
        self.assertEqual(cf.abd_beklenen(_et_ms(24, 0, 16))[:2], ("pre", "2026-12-23"))
        # Kışın 16:00 ET kapanışı TR'de 00:00 (ertesi gün) → kapanış sonrası "after", uygulama hâlâ 22'yi bekler
        self.assertEqual(cf.abd_beklenen(_et_ms(23, 16, 30))[:2], ("after", "2026-12-22"))
        # Yazın 16:00 EDT = 23:00 TR → TR gece yarısını geçince "pre" ve son seans BUGÜN (sonTamamlananSeans)
        yaz = int(datetime(2026, 7, 8, 21, 30, tzinfo=timezone.utc).timestamp() * 1000)   # 17:30 EDT, 00:30 TR
        self.assertEqual(cf.abd_beklenen(yaz)[:2], ("pre", "2026-07-08"))
        self.assertEqual(cf.abd_seans(_et_ms(23, 15, 0))[0], "canli")
        self.assertEqual(cf.abd_beklenen(_et_ms(25, 12))[:2], ("closed", "2026-12-24"))   # Noel
        self.assertEqual(cf.abd_beklenen(_et_ms(28, 10))[:2], ("open", "2026-12-24"))

    def test_yaz_saati(self):
        yaz = int(datetime(2026, 7, 1, 14, 0, tzinfo=timezone.utc).timestamp() * 1000)    # 10:00 EDT
        self.assertEqual(cf.et(yaz)["dk"], 600)
        kis = int(datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc).timestamp() * 1000)   # 10:00 EST
        self.assertEqual(cf.et(kis)["dk"], 600)

    def test_23ara_arizasi_eski_gizli_yeni_gorunur(self):
        g = _gunluk([(18, 700), (21, 720), (22, None), (23, 735)])
        s = _saatlik([(21, 720), (22, 732.19), (23, 735)])
        r = cf.abd_degisim_degerlendir("META", g, s, _et_ms(23, 10, 44))
        self.assertEqual(r["durum"], "kirmizi")
        self.assertTrue(r["aciklama"].startswith("günlük değişim gizli"))
        self.assertIn("1.8.3: GİZLİ (önceki 2026-12-21)", r["aciklama"])
        self.assertIn("#928: görünür (önceki 2026-12-22)", r["aciklama"])

    def test_saatlik_de_eksikse_ikisi_gizli(self):
        g = _gunluk([(21, 720), (22, None), (23, 735)])
        s = _saatlik([(21, 720)])
        r = cf.abd_degisim_degerlendir("GOOG", g, s, _et_ms(23, 10, 44))
        self.assertIn("#928: GİZLİ", r["aciklama"])

    def test_dolu_bar_yesil_ve_saatlik_gerekmez(self):
        g = _gunluk([(21, 720), (22, 730), (23, 735)])
        self.assertFalse(cf.saatlik_gerekir(g, _et_ms(23, 10, 44)))
        r = cf.abd_degisim_degerlendir("AAPL", g, None, _et_ms(23, 10, 44))
        self.assertEqual(r["durum"], "ok")
        self.assertIn("1.8.3: görünür (önceki 2026-12-22)", r["aciklama"])

    def test_seans_oncesi_meta_yolu_bos_bari_kapatir(self):
        # 24 Ara 00:16 ET: 23 Ara barı boş ama meta 23 Ara 16:00 ET fiyatını taşıyor → ikisi de görünür
        g = _gunluk([(21, 720), (22, 730), (23, None)], meta_fiyat=731.0, meta_gun=23)
        self.assertFalse(cf.saatlik_gerekir(g, _et_ms(24, 0, 16)))
        r = cf.abd_degisim_degerlendir("META", g, None, _et_ms(24, 0, 16))
        self.assertEqual(r["durum"], "ok", r["aciklama"])

    def test_bugunun_bari_onceki_sayilmaz(self):
        g = _gunluk([(22, 730), (23, 735)])
        self.assertEqual(cf.bar_onceki(g, _et_ms(23, 11))[:2], (730, "2026-12-22"))

    def test_cevap_yoksa_kirmizi_takvim_yoksa_atla(self):
        self.assertEqual(cf.abd_degisim_degerlendir("VOO (ETF)", None, None, _et_ms(23, 11))["durum"], "kirmizi")
        ms = int(datetime(2030, 3, 5, 15, 0, tzinfo=timezone.utc).timestamp() * 1000)
        self.assertEqual(cf.abd_degisim_degerlendir("AAPL", {}, None, ms)["durum"], "atla")

    def test_kule_satirinda_gizli_yazar(self):
        g = _gunluk([(21, 720), (22, None), (23, 735)])
        r = cf.abd_degisim_degerlendir("META", g, _saatlik([(21, 720)]), _et_ms(23, 10, 44))
        ozet = cf.ozet_kur([r], datetime(2026, 12, 23, 15, 44, tzinfo=timezone.utc), "hafta_ici")
        self.assertIn("günlük değişim gizli", ozet["kule_satiri"])

    def test_semboller(self):
        self.assertEqual([s for s, _ in cf.ABD_DEGISIM], ["AAPL", "VOO", "META", "GOOG"])


# ── Günlük değişim referansı (31 Ara 2026: Yahoo emtia 5 dk serisi 200 ile boş, nöbetçi yeşildi) ──
SIMDI = datetime(2026, 12, 31, 8, 15, tzinfo=timezone.utc).timestamp()      # Perşembe 11:15 TSİ


def _sn(gun, saat, dk=0):
    return int(datetime(2026, 12, gun, saat, dk, tzinfo=timezone.utc).timestamp())


def _seri(barlar, meta=None):
    return {"meta": meta or {}, "timestamp": [t for t, _ in barlar], "indicators": {"quote": [{"close": [c for _, c in barlar]}]}}


BOS = {"meta": {"regularMarketPrice": 4300.0}, "indicators": {"quote": [{}]}}


class GunlukDegisimReferansi(unittest.TestCase):
    def test_gece(self):
        self.assertEqual(cf.tr_gece_sn(SIMDI), _sn(30, 21))
        self.assertEqual(cf.tr_gece_sn(_sn(30, 22)), _sn(30, 21))   # 01:00 TSİ
        self.assertEqual(cf.onceki_hafta_ici(datetime(2027, 1, 4, 8, tzinfo=timezone.utc).timestamp()), "2027-01-01")

    def test_31_ara_vakasi(self):
        gunluk = _seri([(_sn(29, 5), 4290.0), (_sn(30, 5), 4295.0)])
        s = cf.gece_referansi_degerlendir("ALTIN", "Altın vadeli", BOS, BOS, gunluk, None, SIMDI)
        self.assertEqual(s["durum"], "kirmizi")
        self.assertIn("5 dk serisi boş", s["aciklama"])
        self.assertIn("1.8.4: günlük değişim GİZLİ", s["aciklama"])
        self.assertIn("1.8.5: görünür (günlük kapanış)", s["aciklama"])

    def test_zincir(self):
        dolu, gunluk = _seri([(_sn(30, 20, 55), 43.0)]), _seri([(_sn(30, 0), 43.0)])
        d = lambda *a, sinif="DOVIZ": cf.gece_referansi_degerlendir(sinif, "x", *a, SIMDI)
        self.assertEqual(d(dolu, None, gunluk, None)["durum"], "ok")
        self.assertIn("1g serisi boş", d(dolu, None, None, None)["aciklama"])
        self.assertIn("60 dk", d(None, _seri([(_sn(30, 20), 43.0)]), gunluk, None)["aciklama"])
        self.assertIn("yalnız son seans", d(None, _seri([(_sn(30, 12), 43.0)]), None, None)["aciklama"])   # 9 saat uzak
        self.assertIn("yalnız son seans", d(None, None, _seri([(_sn(29, 0), 43.0)]), None)["aciklama"])      # bir gün eski
        meta = _seri([(_sn(31, 0), 43.1)], {"chartPreviousClose": 43.0})
        self.assertIn("önceki kapanış alanı", d(None, None, None, meta)["aciklama"])
        self.assertIn("yalnız son seans", d(None, None, None, meta, sinif="EMTIA")["aciklama"])   # emtiada bir gün eski, kullanılmaz
        self.assertIn("yalnız son seans", d(None, None, None, _seri([(_sn(30, 0), 43.1)], {"chartPreviousClose": 43.0}))["aciklama"])

    def test_bos_kapanis_dolu_sayilmaz(self):
        self.assertEqual(cf.dolu_barlar(_seri([(1, None), (2, 0), (3, 5.0)])), [(3, 5.0)])
        self.assertEqual(cf.dolu_barlar(None), [])

    def test_kripto(self):
        gece = _sn(30, 21) * 1000
        d = lambda m, g=None: cf.kripto_referansi_degerlendir("BTCUSDT", m, g, SIMDI)
        self.assertEqual(d([[gece, "88000.1"]])["durum"], "ok")
        self.assertEqual(d([[gece + 3600000, "88000.1"]])["durum"], "kirmizi")   # o saat eksik, sıradaki mum
        self.assertIn("gün açılışı", d([], {"openTime": gece, "openPrice": "88000"})["aciklama"])
        self.assertIn("yalnız son seans", d(None)["aciklama"])

    def test_bist(self):
        d = lambda g, m=None, s=SIMDI: cf.bist_degisim_degerlendir("THYAO", g, m, s)
        self.assertEqual(d(_seri([(_sn(30, 7), 300.0), (_sn(31, 7), 301.0)]))["durum"], "ok")
        bos30 = _seri([(_sn(29, 7), 299.0), (_sn(30, 7), None)])
        self.assertEqual(d(bos30)["durum"], "kirmizi")
        self.assertEqual(d(bos30, _seri([(_sn(31, 7), 301.0)], {"chartPreviousClose": 300.0}))["durum"], "ok")
        self.assertEqual(d(None)["durum"], "kirmizi")
        tatil = d(None, s=datetime(2027, 1, 1, 8, tzinfo=timezone.utc).timestamp())
        self.assertEqual(tatil["durum"], "ok")
        self.assertIn("beklenen kapanış (tatil 2027-01-01)", tatil["aciklama"])
        self.assertEqual(cf.bist_onceki_islem_gunu("2027-01-04"), "2026-12-31")   # yılbaşı Cuma

    def test_fon(self):
        self.assertEqual(cf.fon_degisim_degerlendir("2026-12-30", 200, [1] * 100)["durum"], "ok")
        self.assertEqual(cf.fon_degisim_degerlendir("2026-12-30", 200, [])["durum"], "kirmizi")
        self.assertEqual(cf.fon_degisim_degerlendir("2026-12-30", 429, None)["durum"], "atla")

    def test_butun_turler_denetlenir(self):
        """Her varlık türünde 'günlük değişim' maddesi var; kaynakların hepsi susunca hiçbiri yeşil kalmaz."""
        with mock.patch.object(cf, "json_getir", lambda *a, **k: (200, None, "")), mock.patch.object(cf, "getir", lambda *a, **k: (500, "x")), \
                mock.patch.object(cf, "gist_kontrol", lambda *a: cf.sonuc("FON", "Gist", "ok", "")), mock.patch.object(cf.time, "sleep", lambda s: None):
            sonuclar = cf.kontrol_et("hafta_ici", datetime.fromtimestamp(SIMDI, timezone.utc))
        d = [s for s in sonuclar if s["ad"].endswith("günlük değişim")]
        self.assertEqual({s["sinif"] for s in d}, {"BIST", "ABD", "DOVIZ", "ALTIN", "GUMUS", "EMTIA", "KRIPTO", "FON"})
        self.assertEqual({s["durum"] for s in d}, {"kirmizi"})

    def test_binance_zaman_damgasi_yok(self):
        import inspect
        self.assertNotIn("_=", inspect.getsource(cf.kripto_referansi_kontrol))


# ── Tatil takvimi (1 Oca 2027: #85 ve #86 tatilde kırmızı verdi) ────────────────────────────────
def _z(yil, ay, gun, saat, dk=0):
    return datetime(yil, ay, gun, saat, dk, tzinfo=timezone.utc).timestamp()


def _meta(simdi, yas_sa, acik=True):
    return {"regularMarketPrice": 100.0, "chartPreviousClose": 99.0, "regularMarketTime": simdi - yas_sa * 3600,
            "currentTradingPeriod": {"regular": {"start": simdi - 3600, "end": simdi + 3600 if acik else simdi - 60}}}


class TatilTakvimi(unittest.TestCase):
    def test_takvim(self):
        t = lambda sinif, *z: cf.piyasa_takvimi(sinif, _z(*z))[0]
        for s in ("BIST", "ABD", "DOVIZ", "ALTIN", "EMTIA"):
            self.assertEqual(t(s, 2027, 1, 1, 14, 46), "tatil", s)
            self.assertNotEqual(t(s, 2027, 1, 4, 8, 46), "tatil", s)
        for s in ("BIST", "DOVIZ", "ALTIN", "GUMUS", "EMTIA"):      # gerçek sınav: 4 Oca sabah koşusu
            self.assertEqual(t(s, 2027, 1, 4, 8, 46), "acik", s)
        self.assertEqual(t("ABD", 2027, 1, 4, 8, 46), "kapali")      # 03:46 ET
        self.assertEqual(t("ABD", 2027, 1, 4, 16), "acik")
        self.assertEqual(t("BIST", 2027, 1, 4, 7, 30), "kapali")     # 10:30 TSİ: gecikme payı
        # Yarım günler
        self.assertEqual(t("BIST", 2027, 10, 28, 8, 46), "acik")
        self.assertEqual(t("BIST", 2027, 10, 28, 14, 46), "yarim")
        self.assertEqual(t("ABD", 2027, 11, 26, 17, 59), "acik")
        self.assertEqual(t("ABD", 2027, 11, 26, 18), "yarim")
        self.assertEqual(t("EMTIA", 2027, 1, 18, 14, 46), "acik")    # MLK: 14:30 ET'ye dek işlem var
        self.assertEqual(t("EMTIA", 2027, 1, 18, 19, 30), "yarim")
        self.assertEqual(t("EMTIA", 2027, 1, 19, 0), "acik")         # 19:00 ET: yeni işlem günü açıldı
        # Piyasalar ayrı ayrı: biri kapalıyken öbürü açık
        self.assertEqual(t("ABD", 2027, 1, 18, 16), "tatil")
        self.assertEqual(t("DOVIZ", 2027, 1, 18, 16), "acik")
        self.assertEqual(t("BIST", 2027, 4, 23, 8, 46), "tatil")
        self.assertEqual(t("EMTIA", 2027, 4, 23, 8, 46), "acik")
        # New York akşamı: 31 Ara 18:00 ET sonrası yılbaşı işlem günüdür; 1 Oca 17:00 ET sonrası hafta sonu
        self.assertEqual(t("ALTIN", 2026, 12, 31, 22, 30), "kapali")
        self.assertEqual(t("ALTIN", 2026, 12, 31, 23), "tatil")
        self.assertEqual(t("DOVIZ", 2026, 12, 31, 21, 59), "acik")
        self.assertEqual(t("DOVIZ", 2026, 12, 31, 22), "tatil")
        self.assertEqual(t("DOVIZ", 2027, 1, 1, 22), "kapali")
        self.assertEqual(t("ABD", 2028, 1, 4, 16), "bilinmiyor")
        self.assertEqual(t("EMTIA", 2028, 1, 4, 16), "bilinmiyor")

    def test_1_oca_kosusu_yesil(self):
        """#86'nın yedi kırmızısı (08:47Z): USD/TRY 5,0 sa, EUR/TRY 4,6 sa eski; beş emtianın 5 dk serisi boş."""
        s = _z(2027, 1, 1, 8, 47)
        gunluk = _seri([(_z(2026, 12, 30, 5), 1.0), (_z(2026, 12, 31, 5), 1.0)])
        sonuclar = [cf.yahoo_degerlendir("DOVIZ", "USD/TRY", _meta(s, 5.0), s), cf.yahoo_degerlendir("DOVIZ", "EUR/TRY", _meta(s, 4.6), s)]
        sonuclar += [cf.gece_referansi_degerlendir(k, a, BOS, None, gunluk, None, s) for k, a in
                     (("ALTIN", "Altın"), ("GUMUS", "Gümüş"), ("EMTIA", "Petrol"), ("EMTIA", "Bakır"), ("EMTIA", "Doğalgaz"))]
        self.assertEqual({x["durum"] for x in sonuclar}, {"ok"})
        self.assertTrue(all("beklenen kapanış (tatil 2027-01-01)" in x["aciklama"] for x in sonuclar))
        ozet = cf.ozet_kur(sonuclar, datetime.fromtimestamp(s, timezone.utc), "hafta_ici")
        self.assertEqual(ozet["durum"], "yesil")
        self.assertIsNone(ozet["olay"])
        self.assertEqual(ozet["kule_satiri"], "Canlı fiyat ✓ 11:47 · beklenen kapanış: BIST, ABD, Döviz, Altın, Gümüş, Emtia")

    def test_4_oca_ayni_ariza_kirmizi_ve_olay(self):
        s = _z(2027, 1, 4, 8, 47)
        gunluk = _seri([(_z(2026, 12, 31, 5), 1.0)])
        sonuclar = [cf.yahoo_degerlendir("DOVIZ", "USD/TRY", _meta(s, 5.0), s),
                    cf.gece_referansi_degerlendir("EMTIA", "Petrol", BOS, None, gunluk, None, s), cf.sonuc("BIST", "THYAO", "ok", "x")]
        ozet = cf.ozet_kur(sonuclar, datetime.fromtimestamp(s, timezone.utc), "hafta_ici")
        self.assertEqual(ozet["durum"], "kirmizi")
        self.assertEqual(ozet["olay"]["baslik"], "Canlı fiyat aksaması 11:47: Döviz, Emtia")
        self.assertEqual(len(ozet["olay"]["maddeler"]), 2)
        self.assertEqual(cf.defter_ekle([], ozet)[0]["olay"], ozet["olay"])
        self.assertNotIn("beklenen kapanış", ozet["kule_satiri"])

    def test_takvim_acikken_yahoo_kapali_dese_de_kirmizi(self):
        s = _z(2027, 1, 4, 8, 47)
        x = cf.yahoo_degerlendir("BIST", "THYAO", _meta(s, 89, acik=False), s)
        self.assertEqual(x["durum"], "kirmizi")
        self.assertIn("takvime göre piyasa açık", x["aciklama"])
        self.assertEqual(cf.yahoo_degerlendir("ABD", "AAPL", _meta(s, 83, acik=False), s)["durum"], "ok")   # ABD henüz kapalı

    def test_tatil_donmus_kaynagi_ve_bos_veriyi_ortmez(self):
        s = _z(2027, 1, 1, 8, 47)
        self.assertEqual(cf.yahoo_degerlendir("DOVIZ", "USD/TRY", _meta(s, 8 * 24), s)["durum"], "kirmizi")
        self.assertEqual(cf.yahoo_degerlendir("DOVIZ", "USD/TRY", {}, s)["durum"], "kirmizi")
        self.assertEqual(cf.gece_referansi_degerlendir("EMTIA", "Petrol", BOS, None, BOS, None, s)["durum"], "kirmizi")   # 1g de boş

    def test_spot_altin(self):
        s = _z(2027, 1, 1, 8, 47)
        self.assertEqual(cf.gold_degerlendir("ALTIN", "XAU", {"price": 1, "updatedAt": s - 7200}, s)["durum"], "ok")
        s = _z(2027, 1, 4, 8, 47)
        self.assertEqual(cf.gold_degerlendir("ALTIN", "XAU", {"price": 1, "updatedAt": s - 7200}, s)["durum"], "kirmizi")


if __name__ == "__main__":
    unittest.main()
