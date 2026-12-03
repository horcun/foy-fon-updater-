"""canli_fiyat.py kural testleri — ağsız (python -m unittest test_canli_fiyat)."""
import unittest
from datetime import date, datetime, timezone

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
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", liste, taze, SIMDI, False)["durum"], "ok")
        eski = datetime.fromtimestamp(SIMDI - 40 * 3600, timezone.utc).isoformat()
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", liste, eski, SIMDI, False)["durum"], "kirmizi")
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", liste, eski, SIMDI, True)["durum"], "ok")   # hafta sonu eşiği 54 sa
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", [], taze, SIMDI, False)["durum"], "kirmizi")
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", None, taze, SIMDI, False)["durum"], "kirmizi")
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", liste, None, SIMDI, False)["durum"], "kirmizi")
        sifirli = [[f"K{i}", "Ad", 0] for i in range(300)]
        self.assertEqual(cf.gist_degerlendir("FON", "Gist", sifirli, taze, SIMDI, False)["durum"], "kirmizi")

    def test_tefas(self):
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 200, [1] * 500)["durum"], "ok")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 200, [1] * 10)["durum"], "kirmizi")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 200, None)["durum"], "kirmizi")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", None, None)["durum"], "kirmizi")
        self.assertEqual(cf.tefas_degerlendir("FON", "T", 429, None)["durum"], "atla")   # hız sınırı kırmızı sayılmaz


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
        metin = cf.telegram_metni(kirmizi, "https://github.com/x/actions/runs/1")
        self.assertIn("THYAO: fiyat gelmedi", metin)
        self.assertIn("Denetlenemeyen: T", metin)
        self.assertEqual(metin.count("\n- "), 1)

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


if __name__ == "__main__":
    unittest.main()
