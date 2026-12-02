// ─── MEVDUAT — vadeli mevduat varlığı (1.7.5) ──────────────────────────────
// Orçun, 5 Kas 2026: "kullanıcı kendi bankasının ona verdiği şartları burada
// birebir kopyalayacak … vade günü geldiğinde bizim portföyümüzde de o tutarın
// faizi karşılığında meblağ artacak." · "Bankalardaki mevduat sistemi nasılsa
// kullanıcı içinde birebir aynısı olmalı … meblağlar tutarlar gerçek mevduat
// hesabına çok yakın olmalı."
// Kararlar (5 Kas): stopajı kullanıcı girer · vade sonunda aynı şartlarla
// yenilenir (kapatılabilir) · değer vade sonunda artar · TL/USD/EUR · ücretsiz.
// Tasarım: belgeler/tasarim-mevduat.md
//
// BANKA HESABI (dönem başına, kuruşa yuvarlanır — dekonttaki sıra):
//   brüt faiz = bakiye × yıllık oran/100 × gün / taban      (taban 365)
//   stopaj    = brüt faiz × stopaj/100
//   net faiz  = brüt − stopaj ;  yeni bakiye = bakiye + net
// Yenilemede anapara = önceki net bakiye (bileşik), oran ve gün aynı.
//
// MODEL — kayıt:
//   type: 'Mevduat', quantity = açılış anaparası (kendi biriminde; değişmez)
//   mevduat: { pb, anapara, oran, stopaj, gun, acilis 'YYYY-MM-DD', taban,
//              yenile, bitisDonemi (yenileme kapalıysa son dönem no), donem }
//   unitPriceNative = bakiye / anapara  (birim değer; açılışta 1)
//   unitPrice       = birim × kur (TL; TL mevduatta kur 1) · value = quantity × unitPrice
// Faiz fiyat gibi işler: miktar değişmez → deftere satır yazılmaz, faiz getiri
// olarak görünür (katkı sayılsaydı getiri 0 çıkardı).
//
// Bu dosya SAFTIR: ağ, depolama, arayüz, saat yok — "bugün" çağırandan gelir.

export const MEVDUAT_BIRIMLERI = ['TL', 'USD', 'EUR'];
const GUN_MS = 86400000;
const MAX_DONEM = 5000; // savunma: bozuk kayıtta sonsuz döngü yok (1 günlük vade ≈ 13 yıl)

const yuvarla2 = (x) => Math.round((x + Number.EPSILON) * 100) / 100;
const sayi = (x) => {
  const n = typeof x === 'number' ? x : parseFloat(String(x ?? '').replace(',', '.'));
  return Number.isFinite(n) ? n : NaN;
};

// ── Tarih (YYYY-MM-DD, takvim günü; saat dilimi yok) ──────────────────────
function gunNo(ymd) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(ymd || ''));
  if (!m) return NaN;
  const t = Date.UTC(+m[1], +m[2] - 1, +m[3]);
  const d = new Date(t);
  // 2026-02-30 gibi taşan tarihleri reddet
  if (d.getUTCFullYear() !== +m[1] || d.getUTCMonth() !== +m[2] - 1 || d.getUTCDate() !== +m[3]) return NaN;
  return t / GUN_MS;
}
function ymdNo(no) {
  const d = new Date(no * GUN_MS);
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}-${String(d.getUTCDate()).padStart(2, '0')}`;
}
export function tarihGecerliMi(ymd) { return Number.isFinite(gunNo(ymd)); }
export function tarihEkle(ymd, gun) { return ymdNo(gunNo(ymd) + gun); }
export function gunFarki(a, b) { return gunNo(b) - gunNo(a); }

export function mevduatMi(asset) { return asset?.type === 'Mevduat'; }

// Mevduatın para birimi. Bilinmeyen değer → 'TL'.
// Mevduat adı (Orçun, 6 Kas: "hangi bankadaki olduğunu görebilmesi iyi olurdu"): isteğe bağlı.
// Boşluklar sadeleşir, en çok MEVDUAT_AD_MAX karakter; boş kalırsa '' (çağıran varsayılanı koyar).
// Ad yalnız gösterimdir: fiyat, birim ve vade `mevduat` alanından gelir, addan değil.
export const MEVDUAT_AD_MAX = 40;
export function mevduatAdiCoz(yazi) {
  return String(yazi ?? '').replace(/\s+/g, ' ').trim().slice(0, MEVDUAT_AD_MAX);
}

export function mevduatBirimi(asset) {
  const pb = asset?.mevduat?.pb;
  return pb === 'USD' || pb === 'EUR' ? pb : 'TL';
}

// ── Doğrulama ─────────────────────────────────────────────────────────────
// null → geçerli; aksi hâlde hatalı alanın adı (arayüz mesajı seçer).
export function kosulHatasi(k) {
  if (!k || typeof k !== 'object') return 'kayit';
  const anapara = sayi(k.anapara), oran = sayi(k.oran), stopaj = sayi(k.stopaj), gun = sayi(k.gun);
  if (!(anapara > 0)) return 'anapara';
  if (!(oran >= 0 && oran <= 1000)) return 'oran';
  if (!(stopaj >= 0 && stopaj < 100)) return 'stopaj';
  if (!(Number.isInteger(gun) && gun >= 1 && gun <= 3660)) return 'gun';
  if (!tarihGecerliMi(k.acilis)) return 'acilis';
  return null;
}

// Arayüzden gelen ham girdiyi kayıt biçimine çevirir (sayılar sayı olur).
export function kosulOlustur({ pb = 'TL', anapara, oran, stopaj = 0, gun, acilis, yenile = true, taban = 365 }) {
  const k = {
    pb: MEVDUAT_BIRIMLERI.includes(pb) ? pb : 'TL',
    anapara: yuvarla2(sayi(anapara)),
    oran: sayi(oran),
    stopaj: sayi(stopaj === '' || stopaj == null ? 0 : stopaj),
    gun: Math.round(sayi(gun)),
    acilis: String(acilis || ''),
    taban: taban === 360 ? 360 : 365,
    yenile: yenile !== false,
    bitisDonemi: yenile === false ? 1 : null,
    donem: 0,
  };
  return k;
}

// ── Dönem hesabı ──────────────────────────────────────────────────────────
// Tek dönemin faizi, bankanın dekontundaki gibi.
export function donemFaizi(bakiye, k) {
  const taban = k?.taban === 360 ? 360 : 365;
  const brut = yuvarla2(bakiye * sayi(k.oran) / 100 * sayi(k.gun) / taban);
  const stopaj = yuvarla2(brut * sayi(k.stopaj) / 100);
  return { brut, stopaj, net: yuvarla2(brut - stopaj) };
}

// n dönem sonra bakiye (kendi biriminde, kuruşlu).
export function bakiyeDonemSonra(k, n) {
  let b = yuvarla2(sayi(k.anapara));
  const son = Math.min(Math.max(0, Math.floor(n)), MAX_DONEM);
  for (let i = 0; i < son; i++) b = yuvarla2(b + donemFaizi(b, k).net);
  return b;
}

// `ymd` gününün sonunda tamamlanmış dönem sayısı. Vade günü dahil: vade
// sabahı faiz hesaba geçer (banka da o gün öder).
export function tamamlananDonem(k, ymd) {
  const fark = gunFarki(k.acilis, ymd);
  if (!Number.isFinite(fark) || fark < 0) return 0;
  let n = Math.floor(fark / sayi(k.gun));
  if (k.bitisDonemi != null) n = Math.min(n, k.bitisDonemi);
  return Math.min(n, MAX_DONEM);
}

// `ymd` günündeki bakiye — GÜNLÜK NET FAİZ İŞLER (Orçun, 18 Kas 2026: "mevduatın günde ne
// kadar verdiğini görmek hoşuna gidebilir kullanıcının aynı para piyasası fonu gibi").
// Dönemin net faizi (stopaj düşülmüş) dönem günlerine eşit bölünür; geçen gün kadarı eklenir.
// Vade günü tam dönem faizi zaten bakiyede → sıçrama yok, vade sonu toplamı değişmez.
// Biten mevduatta (son vade geçti) işlemez.
export function bakiyeTarihte(k, ymd) {
  const n = tamamlananDonem(k, ymd);
  const b = bakiyeDonemSonra(k, n);
  if (k.bitisDonemi != null && n >= k.bitisDonemi) return b;
  const gun = sayi(k.gun);
  const fark = gunFarki(k.acilis, ymd);
  if (!Number.isFinite(fark) || fark <= 0 || !(gun > 0)) return b;
  const gecen = fark - n * gun;
  if (!(gecen > 0)) return b;
  return yuvarla2(b + donemFaizi(b, k).net * Math.min(gecen, gun) / gun);
}

// `ymd` günündeki birim değer (bakiye / anapara). Açılıştan önce 1.
export function birimTarihte(k, ymd) {
  const a = sayi(k.anapara);
  if (!(a > 0)) return 1;
  return bakiyeTarihte(k, ymd) / yuvarla2(a);
}

// Kartın ihtiyaç duyduğu her şey.
//   bakiye        — bugünkü bakiye (kendi biriminde)
//   vade          — sıradaki vade günü (bittiyse null)
//   kalanGun      — vadeye kalan gün (bittiyse null)
//   vadeSonuBakiye— sıradaki vadede ulaşılacak bakiye (bittiyse null)
//   bitti         — yenileme kapalı ve son vade geçti
export function mevduatDurumu(k, bugun) {
  const donem = tamamlananDonem(k, bugun);
  const bakiye = bakiyeTarihte(k, bugun);
  const donemBasi = bakiyeDonemSonra(k, donem);
  const bitti = k.bitisDonemi != null && donem >= k.bitisDonemi;
  if (bitti) return { donem, bakiye, vade: null, kalanGun: null, vadeSonuBakiye: null, bitti: true };
  const vade = tarihEkle(k.acilis, (donem + 1) * sayi(k.gun));
  return {
    donem, bakiye, vade,
    kalanGun: gunFarki(bugun, vade),
    vadeSonuBakiye: yuvarla2(donemBasi + donemFaizi(donemBasi, k).net),
    bitti: false,
  };
}

// Yenileme açık/kapalı. Kapatılınca mevduat SIRADAKİ vadede biter (o vadenin
// faizi yine eklenir — banka da vadeyi bozmadan öder). Biten mevduat yeniden
// açılmaz: yeni şartla yeni mevduat eklenir.
export function yenilemeAyarla(k, yenile, bugun) {
  const donem = tamamlananDonem(k, bugun);
  if (k.bitisDonemi != null && donem >= k.bitisDonemi) return k; // bitti
  if (yenile) return { ...k, yenile: true, bitisDonemi: null };
  return { ...k, yenile: false, bitisDonemi: donem + 1 };
}

// ── Fiyat yazımı ──────────────────────────────────────────────────────────
// marketPolicy.applyPriceUpdate bu fonksiyona yönlendirir (tek yazma yolu).
// kur: TL mevduatta yok sayılır (1); USD/EUR'da güncel kur (TL). Kur geçersizse
// kayıttaki son kur (unitPrice / unitPriceNative) kullanılır.
export function mevduatFiyatla(asset, { kur = null, bugun } = {}) {
  const k = asset?.mevduat;
  if (!k || kosulHatasi(k) || !tarihGecerliMi(bugun)) return asset;
  const pb = mevduatBirimi(asset);
  const donem = tamamlananDonem(k, bugun);
  const birim = birimTarihte(k, bugun);
  let fx = 1;
  if (pb !== 'TL') {
    const eskiN = parseFloat(asset.unitPriceNative), eskiTL = parseFloat(asset.unitPrice);
    const eskiKur = eskiN > 0 && eskiTL > 0 ? eskiTL / eskiN : null;
    fx = Number.isFinite(kur) && kur > 0 ? kur : eskiKur;
    if (!(fx > 0)) return { ...asset, mevduat: { ...k, donem }, unitPriceNative: String(birim) };
  }
  const qty = parseFloat(String(asset.quantity ?? '0').replace(/,/g, '.')) || 0;
  const unitTL = birim * fx;
  return {
    ...asset,
    mevduat: { ...k, donem },
    unitPriceNative: String(birim),
    unitPrice: String(unitTL),
    value: String(Math.round(qty * unitTL * 100) / 100),
  };
}

// ── Tutar girdisi: binlik ayraç (Orçun, 5 Kas: "3 hanelerde … nokta koyalım",
// Özgürlük sekmesindeki yıllık harcama gibi) ─────────────────────────────
// TR: 1.500.000,50 (nokta binlik, virgül ondalık) · EN: 1,500,000.50.
// Ondalık en çok 2 hane (kuruş/cent). Yazarken çağrılır; çözümü tutarGirdisiCoz.
export function tutarGirdisiBicimle(ham, dil = 'tr') {
  const ond = dil === 'en' ? '.' : ',';
  const grp = dil === 'en' ? ',' : '.';
  const s = String(ham ?? '').split(grp).join('');
  const i = s.indexOf(ond);
  const tam = (i < 0 ? s : s.slice(0, i)).replace(/\D/g, '').replace(/^0+(?=\d)/, '');
  const gruplu = tam.replace(/\B(?=(\d{3})+(?!\d))/g, grp);
  if (i < 0) return gruplu;
  const kus = s.slice(i + 1).replace(/\D/g, '').slice(0, 2);
  return `${gruplu || '0'}${ond}${kus}`;
}
export function tutarGirdisiCoz(yazi, dil = 'tr') {
  const ond = dil === 'en' ? '.' : ',';
  const grp = dil === 'en' ? ',' : '.';
  const n = parseFloat(String(yazi ?? '').split(grp).join('').replace(ond, '.'));
  return Number.isFinite(n) ? n : NaN;
}
