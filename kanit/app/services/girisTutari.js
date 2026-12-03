// ─── GİRİŞ TUTARI — kullanıcının YAZDIĞI para biriminde saklanan tutarlar ─────
// 9 Eki 2026 (Orçun, iPad'de EN + USD ile yabancı kullanıcı denemesi): dolarla
// girilen gelir/gider/katkı zamanla küsuratlı görünüyordu. Kök neden: her tutar
// GİRİŞ anındaki kurla TL'ye çevrilip TL saklanıyor, ekranda BUGÜNKÜ kurla geri
// çevriliyordu → kur oynadıkça 5.000 $ → 4.987 $.
//
// Kural (para + birim birlikte saklanır):
//   • Kullanıcının yazdığı tutar ve birimi saklanır: { tutar, pb }.
//   • Ekran birimi = giriş birimi ise ekranda YAZILAN tutar görünür (kur yok).
//   • TL karşılığı (hesaplar, ay kaydı, özgürlük hedefi) gerçek kurla türetilir;
//     gerçek kur yoksa SON BİLİNEN TL değeri korunur — yedek/sahte kur
//     (açılıştaki 1, ağ yokken 38,5 / 42) hiçbir zaman kayda yazılmaz.
//   • Eski kayıtlarda giriş bilgisi yoktur → TL girilmiş sayılır: TL kullanan
//     herkes için davranış BİREBİR aynı.
// Bu dosya SAFTIR: depolamaya, ağa, arayüze dokunmaz.

export const BIRIMLER = ['TL', 'USD', 'EUR'];

// Gerçek kur: sonlu ve 1'den büyük (açılış yer tutucusu { USD: 1 } elenir).
export function kurGecerliMi(k) {
  return typeof k === 'number' && Number.isFinite(k) && k > 1;
}

// Giriş kaydı geçerli mi: { tutar > 0 (sonlu), pb ∈ BIRIMLER }
export function girisGecerliMi(g) {
  return !!g && BIRIMLER.includes(g.pb) && typeof g.tutar === 'number'
    && Number.isFinite(g.tutar) && g.tutar > 0;
}

// Ekranda yazılan tutardan giriş kaydı (boş/geçersiz → null).
export function girisKaydi(tutar, pb) {
  const g = { tutar: Number(tutar), pb };
  return girisGecerliMi(g) ? g : null;
}

// Girişin TL karşılığı (tam sayı). TL girişi kursuz; döviz girişi gerçek kur
// yoksa null (çağıran son bilinen TL değerini korur).
export function girisTL(g, kurlar) {
  if (!girisGecerliMi(g)) return null;
  if (g.pb === 'TL') return Math.round(g.tutar);
  const k = kurlar?.[g.pb];
  return kurGecerliMi(k) ? Math.round(g.tutar * k) : null;
}

// Ekranda gösterilecek tutar (ekran biriminde, tam sayı).
//   tl     : saklı TL değeri (hesapların gördüğü)
//   g      : giriş kaydı (yoksa eski kayıt)
//   ekranPB: kullanıcının seçtiği birim
//   kurlar : ekran çevirisi için kurlar (mevcut davranış: exchangeRates)
export function gosterimTutari(tl, g, ekranPB, kurlar) {
  if (girisGecerliMi(g) && g.pb === ekranPB) return Math.round(g.tutar);
  const n = Number(tl);
  if (!Number.isFinite(n)) return 0;
  if (ekranPB === 'TL') return Math.round(n);
  return Math.round(n / (kurlar?.[ekranPB] || 1));
}

// Gelir kalemleri: { id, name, amount(TL), girisTutar?, girisPB? }.
// Döviz girişli kalemlerin TL tutarını gerçek kurla tazeler. Hiçbir kalem
// değişmezse AYNI dizi döner (React yeniden çizim / kayıt döngüsü olmaz).
export function kalemGirisi(k) {
  return k && k.girisPB != null ? { tutar: Number(k.girisTutar), pb: k.girisPB } : null;
}
//   alan: TL tutarın tutulduğu alan ('amount' gelir kalemi, 'amt' ek katkı).
export function gelirKalemleriniKurla(liste, kurlar, alan = 'amount') {
  if (!Array.isArray(liste)) return liste;
  let degisti = false;
  const yeni = liste.map(k => {
    const g = kalemGirisi(k);
    if (!g || g.pb === 'TL') return k;
    const tl = girisTL(g, kurlar);
    if (tl == null || Number(k[alan]) === tl) return k;
    degisti = true;
    return { ...k, [alan]: tl };
  });
  return degisti ? yeni : liste;
}

// TL → ekran birimi çeviren biçimleyiciler (fmtCompact gibi) için: girişin
// birimi ekran birimiyse, biçimleyicinin AYNI kurla geri böleceği TL değeri
// verilir → ekranda yazılan tutarın kendisi çıkar. Aksi hâlde saklı TL.
export function ekranIcinTL(tl, g, ekranPB, kurlar) {
  if (!girisGecerliMi(g) || g.pb !== ekranPB) return tl;
  if (g.pb === 'TL') return g.tutar;
  const k = kurlar?.[ekranPB];
  return typeof k === 'number' && k > 0 ? g.tutar * k : tl;
}

// Metin olarak saklanan TL parametresi (yıllık gider, aylık katkı): döviz
// girişliyse gerçek kurla tazelenmiş TL metni; değişmeyecekse null.
export function parametreyiKurla(tlMetin, g, kurlar) {
  if (!girisGecerliMi(g) || g.pb === 'TL') return null;
  const tl = girisTL(g, kurlar);
  if (tl == null) return null;
  const yeni = String(tl);
  return yeni === String(tlMetin ?? '') ? null : yeni;
}

// Gerçek kurları birleştir: yeni değer geçersizse eskisi kalır; hiçbir şey
// değişmediyse AYNI nesne döner.
export function gercekKurlariBirlestir(onceki, yeni) {
  const sonuc = { ...(onceki || {}) };
  let degisti = !onceki;
  for (const pb of ['USD', 'EUR']) {
    const k = yeni?.[pb];
    if (kurGecerliMi(k) && sonuc[pb] !== k) { sonuc[pb] = k; degisti = true; }
  }
  if (!kurGecerliMi(sonuc.USD) && !kurGecerliMi(sonuc.EUR)) return onceki ?? null;
  return degisti ? sonuc : onceki;
}
