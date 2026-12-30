"""canli_fiyat.py kural testleri — ağsız (python -m unittest test_canli_fiyat)."""
import contextlib
import io
import json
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
    """30 Ara 2026: kimliksiz istek paylaşılan IP'de 403 aldı → anahtar, raw yedek, teşhis satırı."""
    LISTE = [[f"K{i}", "Ad", 1.5] for i in range(300)]

    def kos(self, yanitlar, token="gizli-anahtar"):
        istekler = []

        def sahte(istek, timeout=None):
            istekler.append(istek)
            kod, govde, basliklar = yanitlar[istek.full_url]
            h = Message()
            for k, v in basliklar.items():
                h[k] = v
            if kod != 200:
                raise urllib.error.HTTPError(istek.full_url, kod, "hata", h, io.BytesIO(govde.encode()))
            r = mock.MagicMock(status=200, headers=h)
            r.read.return_value = govde.encode()
            r.__enter__.return_value = r
            return r

        cikti = io.StringIO()
        with mock.patch.object(cf.urllib.request, "urlopen", sahte), mock.patch.object(cf.time, "sleep"), \
                mock.patch.dict(cf.os.environ, {"GITHUB_TOKEN": token}), contextlib.redirect_stdout(cikti):
            s = cf.gist_kontrol(SIMDI, 30)
        return s, istekler, cikti.getvalue()

    API = cf.GIST_API + cf.GIST_ID
    SINIR = {"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "0"}

    def test_anahtar_yalniz_apiye_gider(self):
        taze = datetime.fromtimestamp(SIMDI - 3600, timezone.utc).isoformat()
        gj = {"updated_at": taze, "files": {cf.GIST_YAT_DOSYA: {"raw_url": cf.GIST_RAW}}}
        s, ist, _ = self.kos({self.API: (200, json.dumps(gj), {}), cf.GIST_RAW: (200, json.dumps(self.LISTE), {})})
        self.assertEqual(s["durum"], "ok")
        self.assertEqual(ist[0].get_header("Authorization"), "Bearer gizli-anahtar")
        self.assertIsNone(ist[1].get_header("Authorization"))
        self.assertNotIn("Authorization", cf.gist_basliklari(""))

    def test_403_ve_429_yedek_saglamsa_belirsiz(self):
        for kod, deneme in ((403, 2), (429, 1)):   # tekrar deneme sayısı artmadı
            s, ist, cikti = self.kos({self.API: (kod, '{"message": "API rate limit exceeded"}', self.SINIR),
                                      cf.GIST_RAW: (200, json.dumps(self.LISTE), {})})
            self.assertEqual(s["durum"], "atla")
            self.assertIn("yaşı ölçülemedi", s["aciklama"])
            self.assertEqual([i.full_url for i in ist], [self.API] * deneme + [cf.GIST_RAW])
            self.assertIn(f"HTTP {kod}", cikti)
            self.assertIn("x-ratelimit-remaining=0", cikti)
            self.assertIn("API rate limit exceeded", cikti)
            self.assertNotIn("gizli-anahtar", cikti)

    def test_yedek_de_bozuksa_kirmizi(self):
        for yedek in ((500, "", {}), (200, "[]", {}), (200, "bozuk", {})):
            s, _, _ = self.kos({self.API: (403, "", self.SINIR), cf.GIST_RAW: yedek})
            self.assertEqual(s["durum"], "kirmizi")

    def test_diger_hatalar_kirmizi_kalir(self):
        s, ist, _ = self.kos({self.API: (404, "", {})})
        self.assertEqual(s["durum"], "kirmizi")
        self.assertNotIn(cf.GIST_RAW, [i.full_url for i in ist])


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


if __name__ == "__main__":
    unittest.main()
