"""update_fon.py — saf kurallar (ağ yok). Koşum: python -m unittest test_update_fon"""
import json
import os
import tempfile
import unittest

import update_fon as u

YAT = [["AAK", "ATA PORTFÖY ÇOKLU VARLIK", 34.31], ["TGE", "TGE FON", 0.29]]
EMK = [["AEK", "AGESA BORÇLANMA ARAÇLARI GRUP EMEKLİLİK", 0.395381],
       ["AEH", "AGESA HİSSE SENEDİ EMEKLİLİK", 1.290536]]


class Bicim(unittest.TestCase):
    def test_sifir_ve_bos_fiyat_atilir(self):
        ham = [{"fonKodu": "A", "fonUnvan": "a", "fiyat": 1.23456789},
               {"fonKodu": "B", "fonUnvan": "b", "fiyat": 0},
               {"fonKodu": "C", "fonUnvan": "c", "fiyat": None},
               {"fonKodu": "D", "fonUnvan": "d"}]
        self.assertEqual(u.foy_bicimi(ham), [["A", "a", 1.234568]])


class Ayikla(unittest.TestCase):
    def test_cakisma_yoksa_aynen(self):
        self.assertEqual(u.emk_ayikla(YAT, EMK), (EMK, []))

    def test_cakisan_kod_emk_den_cikar_yat_korunur(self):
        emk = EMK + [["AAK", "AYNI KOD EMEKLİLİK", 9.99]]
        temiz, cakisan = u.emk_ayikla(YAT, emk)
        self.assertEqual(cakisan, ["AAK"])
        self.assertEqual(temiz, EMK)


class GistDosyalari(unittest.TestCase):
    def test_iki_dosya_ayri(self):
        d = u.gist_dosyalari(YAT, EMK)
        self.assertEqual(set(d), {"foy-fonlar.json", "foy-emeklilik.json"})
        self.assertEqual(json.loads(d["foy-fonlar.json"]["content"]), YAT)
        self.assertEqual(json.loads(d["foy-emeklilik.json"]["content"]), EMK)

    def test_yat_dosyasi_eski_bicimle_ayni(self):
        # Yayındaki her sürüm bu dosyayı okuyor: biçim bir bayt bile değişmemeli.
        eski = json.dumps(YAT, ensure_ascii=False, separators=(",", ":"))
        self.assertEqual(u.gist_dosyalari(YAT, EMK)["foy-fonlar.json"]["content"], eski)

    def test_emk_alinamazsa_bos_liste_yat_etkilenmez(self):
        for emk in (None, []):
            d = u.gist_dosyalari(YAT, emk)
            self.assertEqual(json.loads(d["foy-emeklilik.json"]["content"]), [])
            self.assertEqual(json.loads(d["foy-fonlar.json"]["content"]), YAT)


class Arsiv(unittest.TestCase):
    def test_kod_basina_dosya_ve_eski_gunler_korunur(self):
        with tempfile.TemporaryDirectory() as dz:
            with open(os.path.join(dz, "AAK.json"), "w", encoding="utf-8") as f:
                json.dump({"kod": "AAK", "daily": {"2026-10-09": 34.0}}, f)
            n = u.arsive_yaz(YAT + EMK, "2026-10-12", "2026-10-12T07:15:00Z", dizin=dz)
            self.assertEqual(n, 4)
            aak = json.load(open(os.path.join(dz, "AAK.json"), encoding="utf-8"))
            self.assertEqual(aak["daily"], {"2026-10-09": 34.0, "2026-10-12": 34.31})
            self.assertEqual(aak["historyFrom"], "2026-10-09")
            aek = json.load(open(os.path.join(dz, "AEK.json"), encoding="utf-8"))
            self.assertEqual(aek["daily"], {"2026-10-12": 0.395381})
            self.assertEqual(aek["historyFrom"], "2026-10-12")


def _arsiv(dz, kod, daily):
    with open(os.path.join(dz, f"{kod}.json"), "w", encoding="utf-8") as f:
        json.dump({"kod": kod, "daily": daily}, f)


class IsGunu(unittest.TestCase):
    def test_hafta_sonu_sayilmaz(self):
        self.assertEqual(u.is_gunu_farki("2026-11-27", "2026-11-30"), 1)  # Cum→Pzt
        self.assertEqual(u.is_gunu_farki("2026-11-30", "2026-12-01"), 1)
        self.assertEqual(u.is_gunu_farki("2026-11-26", "2026-12-01"), 3)
        self.assertEqual(u.is_gunu_farki("2026-11-25", "2026-12-01"), 4)
        self.assertEqual(u.is_gunu_farki("2026-12-01", "2026-12-01"), 0)

    def test_onceki_is_gunu(self):
        self.assertEqual(u.onceki_is_gunu("20261130"), "20261127")  # Pzt→Cum
        self.assertEqual(u.onceki_is_gunu("20261201"), "20261130")


class Tasima(unittest.TestCase):
    """Son bilineni taşı: sabah Gist'ten düşen geç fiyatlı fonlar (ARL vb.)."""
    ONCEKI = [["AAK", "ATA PORTFÖY ÇOKLU VARLIK", 34.0],
              ["ARL", "AK PORTFÖY BİRİNCİ FON SEPETİ FONU", 16.9],
              ["ESK", "KAPANMIŞ FON", 5.0],
              ["YOK", "ARŞİVSİZ FON", 2.0]]

    def test_bugun_olmayan_son_gercek_fiyatla_tasinir(self):
        with tempfile.TemporaryDirectory() as dz:
            _arsiv(dz, "ARL", {"2026-11-27": 16.8, "2026-11-30": 16.95})
            tas, dolan = u.son_bilineni_tasi(YAT, self.ONCEKI, "2026-12-01", dizin=dz)
            # Fiyat Gist'teki değil arşivdeki son GERÇEK fiyat; ad önceki Gist'ten.
            self.assertEqual(tas, [["ARL", "AK PORTFÖY BİRİNCİ FON SEPETİ FONU", 16.95]])
            self.assertEqual(sorted(dolan), ["ESK", "YOK"])

    def test_bugun_olan_fon_tasinmaz_bugunku_fiyat_kalir(self):
        with tempfile.TemporaryDirectory() as dz:
            _arsiv(dz, "AAK", {"2026-11-30": 1.0})
            tas, _ = u.son_bilineni_tasi(YAT, self.ONCEKI[:1], "2026-12-01", dizin=dz)
            self.assertEqual(tas, [])

    def test_uc_is_gunu_siniri(self):
        onceki = [["ARL", "ARL", 1.0]]
        with tempfile.TemporaryDirectory() as dz:
            _arsiv(dz, "ARL", {"2026-11-26": 16.7})          # Per → Pzt 1 Ara: 3 iş günü
            self.assertEqual(len(u.son_bilineni_tasi([], onceki, "2026-12-01", dizin=dz)[0]), 1)
            _arsiv(dz, "ARL", {"2026-11-25": 16.7})          # Çar → 4 iş günü: düşer
            tas, dolan = u.son_bilineni_tasi([], onceki, "2026-12-01", dizin=dz)
            self.assertEqual((tas, dolan), ([], ["ARL"]))
            _arsiv(dz, "ARL", {"2026-11-27": 16.7})          # Cum → Pzt: hafta sonu sayılmaz
            self.assertEqual(len(u.son_bilineni_tasi([], onceki, "2026-11-30", dizin=dz)[0]), 1)

    def test_sifir_bozuk_ve_gelecek_tarihli_arsiv_tasinmaz(self):
        onceki = [["A", "a", 1.0], ["B", "b", 1.0], ["C", "c", 1.0]]
        with tempfile.TemporaryDirectory() as dz:
            _arsiv(dz, "A", {"2026-11-30": 0})
            with open(os.path.join(dz, "B.json"), "w") as f:
                f.write("{bozuk")
            _arsiv(dz, "C", {"2026-12-02": 3.0})
            tas, dolan = u.son_bilineni_tasi([], onceki, "2026-12-01", dizin=dz)
            self.assertEqual(tas, [])
            self.assertEqual(dolan, ["A", "B", "C"])

    def test_haric_kod_tasinmaz(self):
        with tempfile.TemporaryDirectory() as dz:
            _arsiv(dz, "ARL", {"2026-11-30": 16.95})
            tas, _ = u.son_bilineni_tasi([], [["ARL", "x", 1.0]], "2026-12-01",
                                         haric={"ARL"}, dizin=dz)
            self.assertEqual(tas, [])


class _AnaAkis(unittest.TestCase):
    """main() için ağsız düzen: TEFAS, Gist ve arşiv sahte."""
    def setUp(self):
        self.yazilan = {}
        self._cek, self._yaz, self._ars = u.tefas_cek, u.gist_yaz, u.arsive_yaz
        self._oku, self._son = u.gist_oku, u.arsiv_son_fiyat
        u.gist_yaz = lambda d: self.yazilan.update(d)
        u.arsive_yaz = lambda s, *a, **k: len(s)
        u.gist_oku = lambda: {"foy-fonlar.json": [], "foy-emeklilik.json": []}

    def tearDown(self):
        u.tefas_cek, u.gist_yaz, u.arsive_yaz = self._cek, self._yaz, self._ars
        u.gist_oku, u.arsiv_son_fiyat = self._oku, self._son

    def _ham(self, satirlar):
        return [{"fonKodu": k, "fonUnvan": a, "fiyat": f} for k, a, f in satirlar]


class Izolasyon(_AnaAkis):
    """main(): EMK çekimi patlasa da YAT yazılır, EMK boş yazılır."""

    def test_emk_hatasi_yat_i_durdurmaz(self):
        def cek(tip, gun):
            if tip == "EMK":
                raise TimeoutError("TEFAS EMK zaman aşımı")
            return self._ham(YAT)
        u.tefas_cek = cek
        u.main()
        self.assertEqual(json.loads(self.yazilan["foy-fonlar.json"]["content"]), YAT)
        self.assertEqual(json.loads(self.yazilan["foy-emeklilik.json"]["content"]), [])

    def test_yat_hatasi_gist_e_dokunmaz(self):
        def cek(tip, gun):
            if tip == "YAT":
                raise TimeoutError("TEFAS YAT zaman aşımı")
            return self._ham(EMK)
        u.tefas_cek = cek
        with self.assertRaises(TimeoutError):
            u.main()
        self.assertEqual(self.yazilan, {})

    def test_kuru_hicbir_yere_yazmaz(self):
        u.tefas_cek = lambda tip, gun: self._ham(YAT if tip == "YAT" else EMK)
        u.arsive_yaz = lambda *a, **k: self.fail("kuru arşive yazdı")
        u.main(kuru=True)
        self.assertEqual(self.yazilan, {})


class AnaAkisTasima(_AnaAkis):
    """main() ile uçtan uca: taşıma Gist'e girer, arşive GİRMEZ."""
    BUGUN = __import__("datetime").datetime.now().strftime("%Y-%m-%d")

    def setUp(self):
        super().setUp()
        self.arsive = []
        u.arsive_yaz = lambda s, *a, **k: (self.arsive.extend(s), len(s))[1]
        u.arsiv_son_fiyat = lambda kod, dizin=None: {
            "ARL": (self.BUGUN, 16.95), "EMX": (self.BUGUN, 2.5), "AAK": (self.BUGUN, 30.0),
        }.get(kod)
        u.gist_oku = lambda: {
            "foy-fonlar.json": YAT + [["ARL", "AK PORTFÖY BİRİNCİ FON SEPETİ FONU", 16.9]],
            "foy-emeklilik.json": EMK + [["EMX", "GEÇ EMK", 2.4], ["AAK", "ÇAKIŞAN", 1.0]],
        }

    def _gist(self, ad):
        return json.loads(self.yazilan[ad]["content"])

    def test_tasinan_gist_e_girer_arsive_sahte_gun_yazilmaz(self):
        u.tefas_cek = lambda tip, gun: self._ham(YAT if tip == "YAT" else EMK)
        u.main()
        self.assertEqual(self._gist("foy-fonlar.json"),
                         YAT + [["ARL", "AK PORTFÖY BİRİNCİ FON SEPETİ FONU", 16.95]])
        # EMK: geç fon taşınır; YAT'ta olan kod (AAK) EMK'ya taşınmaz (çakışma kuralı).
        self.assertEqual(self._gist("foy-emeklilik.json"), EMK + [["EMX", "GEÇ EMK", 2.5]])
        kodlar = [s[0] for s in self.arsive]
        self.assertNotIn("ARL", kodlar)
        self.assertNotIn("EMX", kodlar)
        self.assertEqual(sorted(kodlar), sorted(s[0] for s in YAT + EMK))

    def test_emk_alinamazsa_tasima_yok_bos_liste(self):
        def cek(tip, gun):
            if tip == "EMK":
                raise TimeoutError("EMK zaman aşımı")
            return self._ham(YAT)
        u.tefas_cek = cek
        u.main()
        self.assertEqual(self._gist("foy-emeklilik.json"), [])
        self.assertIn("ARL", [s[0] for s in self._gist("foy-fonlar.json")])

    def test_gist_okunamazsa_eski_davranis(self):
        def patla():
            raise OSError("ağ yok")
        u.gist_oku = patla
        u.tefas_cek = lambda tip, gun: self._ham(YAT if tip == "YAT" else EMK)
        u.main()
        self.assertEqual(self._gist("foy-fonlar.json"), YAT)
        self.assertEqual(self._gist("foy-emeklilik.json"), EMK)

    def test_yat_tasimasi_bugunku_emk_kodunu_ezmez(self):
        # Önceki Gist'te YAT olarak duran kod bugün EMK'da gerçek fiyatla geldiyse taşınmaz.
        u.gist_oku = lambda: {"foy-fonlar.json": [["AEK", "ESKİ YAT ADI", 9.0]],
                              "foy-emeklilik.json": []}
        u.tefas_cek = lambda tip, gun: self._ham(YAT if tip == "YAT" else EMK)
        u.main()
        self.assertEqual(self._gist("foy-fonlar.json"), YAT)
        self.assertEqual(self._gist("foy-emeklilik.json"), EMK)



class DunTefasAday(_AnaAkis):
    """2 Ara: Gist'ten taşıma kuralından ÖNCE düşmüş fon (ARL) önceki iş gününün
    TEFAS listesinden aday olur; fiyat arşiv ile önceki gün arasından yeni olan."""
    ARL = ["ARL", "AK PORTFÖY BİRİNCİ FON SEPETİ FONU", 17.95]

    def setUp(self):
        super().setUp()
        dt = __import__("datetime")
        self.bugun = dt.datetime.now().strftime("%Y%m%d")
        self.dun = u.onceki_is_gunu(self.bugun)
        self.dun_anahtar = dt.datetime.strptime(self.dun, "%Y%m%d").strftime("%Y-%m-%d")
        # Arşivde ARL'nin son günü önceki günden ESKİ (1 Ara yazılmamıştı).
        eski = (dt.datetime.strptime(self.dun, "%Y%m%d") - dt.timedelta(days=1)).strftime("%Y-%m-%d")
        u.arsiv_son_fiyat = lambda kod, dizin=None: {"ARL": (eski, 17.93)}.get(kod)
        u.gist_oku = lambda: {"foy-fonlar.json": YAT, "foy-emeklilik.json": EMK}

    def _gist(self, ad):
        return json.loads(self.yazilan[ad]["content"])

    def test_aday_listesi_sira_ve_tekrar(self):
        self.assertEqual(u.aday_listesi([["A", "a", 1]], [["B", "b", 2], ["A", "x", 9]]),
                         [["A", "a", 1], ["B", "b", 2]])

    def test_onceki_gunde_olan_onceki_gistte_olmayan_tasinir(self):
        def cek(tip, gun):
            if tip == "YAT":
                return self._ham(YAT + ([self.ARL] if gun == self.dun else []))
            return self._ham(EMK)
        u.tefas_cek = cek
        u.main()
        # Önceki günün gerçek TEFAS fiyatı arşivdekinden yeni → o yazılır.
        self.assertEqual(self._gist("foy-fonlar.json"), YAT + [self.ARL])

    def test_onceki_gun_alinamazsa_eski_davranis(self):
        def cek(tip, gun):
            if gun != self.bugun:
                raise TimeoutError("önceki gün zaman aşımı")
            return self._ham(YAT if tip == "YAT" else EMK)
        u.tefas_cek = cek
        u.main()
        self.assertEqual(self._gist("foy-fonlar.json"), YAT)
        self.assertEqual(self._gist("foy-emeklilik.json"), EMK)

    def test_yeni_olan_fiyat_secilir(self):
        u.arsiv_son_fiyat = self._son          # gerçek arşiv okuyucusu (geçici dizin)
        with tempfile.TemporaryDirectory() as dz:
            _arsiv(dz, "ARL", {"2026-12-01": 18.0})
            tas, _ = u.son_bilineni_tasi([], [self.ARL], "2026-12-02", dizin=dz,
                                         dun_fiyat={"ARL": ("2026-11-30", 17.9)})
            self.assertEqual(tas[0][2], 18.0)      # arşiv daha yeni
            tas, _ = u.son_bilineni_tasi([], [self.ARL], "2026-12-02", dizin=dz,
                                         dun_fiyat={"ARL": ("2026-12-01", 18.1)})
            self.assertEqual(tas[0][2], 18.0)      # aynı gün: arşiv korunur

if __name__ == "__main__":
    unittest.main()
