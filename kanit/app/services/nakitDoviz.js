// ─── DÖVİZ NAKİT — Nakit kartında USD / EUR (1.7.5) ─────────────────────────
// Orçun, 4 Kas 2026: "Cash kısmına USD ve EUOR da ekleyelim eğer kullanıcı cash
// olarak bu 2 birimi girerse cash kısmından girilen tutar hiç değişmesin fakat
// tüm taban TL üzerinden hesaplanmaya devam etsin." · "Tamam, başla. 1.7.5'e al."
//
// MODEL — kayıt Döviz varlığıyla AYNI biçimdedir, yalnız tipi Nakit kalır:
//   type: 'Nakit', nakitPB: 'USD' | 'EUR'   (alan yoksa TL → eski kayıtlar aynen)
//   quantity  = nakdin KENDİ tutarı (1.000 $ → '1000'; hiç değişmez)
//   unitPrice = güncel kur (TL), value = quantity × kur (TL tabanı)
// Fiyat motoru (marketPolicy) ve geçmiş fiyatlar (historicalPrices) bu varlığı
// `fiyatKimligi` ile Döviz olarak görür → kur her turda TL değerini yeniler.
// Muhasebe/getiri motoruna (portfolioReturn, portfolioHistory) DOKUNULMAZ:
// onlar zaten miktar × fiyat ile çalışır.
//
// ESKİ "Cash USD" KAYITLARI (21 Ağu öncesi, kur girişte donmuş TL): nakitPB
// alanı YOKTUR → TL nakdi sayılır, davranışları değişmez (dönüştürme yok).
//
// Bu dosya SAFTIR: ağ, depolama, arayüz yok.

import { kurGecerliMi } from './girisTutari.js';

export const NAKIT_BIRIMLERI = ['TL', 'USD', 'EUR'];
export const NAKIT_SEMBOL = { TL: '₺', USD: '$', EUR: '€' };
export const NAKIT_SIMGE  = { TL: '🇹🇷', USD: '💵', EUR: '💶' };

// Nakdin para birimi. Nakit olmayan ya da alanı olmayan kayıt → 'TL'.
export function nakitBirimi(asset) {
  if (asset?.type !== 'Nakit') return 'TL';
  return asset.nakitPB === 'USD' || asset.nakitPB === 'EUR' ? asset.nakitPB : 'TL';
}

export function dovizNakitMi(asset) {
  return nakitBirimi(asset) !== 'TL';
}

// Fiyat motoru için kimlik: döviz nakdi, aynı birimdeki Döviz varlığı gibi görünür.
// Diğer her kayıt AYNI nesne olarak döner (TL nakit dahil — davranışı değişmez).
export function fiyatKimligi(asset) {
  if (!dovizNakitMi(asset)) return asset;
  return { ...asset, type: 'Doviz', name: asset.nakitPB };
}

// Motorun ürettiği kayda asıl kimliği geri yazar (tip ve ad kullanıcınındır).
export function kimligiGeriAl(asil, sonuc) {
  return { ...sonuc, type: asil.type, name: asil.name };
}

// Yeni döviz nakdinin TL değeri. Gerçek kur yoksa null → kaydedilmez
// (yedek / yer tutucu kur kayda yazılmaz; girisTutari.js kuralı).
export function dovizNakitTL(miktar, kur) {
  const m = Number(miktar);
  if (!(m > 0) || !Number.isFinite(m) || !kurGecerliMi(kur)) return null;
  return Math.round(m * kur);
}

// Ekranda gösterilecek değer İÇİN TL karşılığı. Ekran birimi nakdin kendi
// birimiyse miktar × EKRAN kuru döner → ekran aynı kurla böldüğünde tam miktar
// görünür (1.000 $ hep 1.000 $; iki kur kaynağı arasındaki küsurat sızmaz).
// Diğer her durumda saklı TL değeri.
export function nakitGosterimTL(asset, ekranPB, kurlar) {
  const tl = Number(asset?.value) || 0;
  const pb = nakitBirimi(asset);
  if (pb === 'TL' || pb !== ekranPB) return tl;
  const k = kurlar?.[pb];
  const m = parseFloat(String(asset?.quantity ?? '0').replace(/,/g, '.')) || 0;
  return kurGecerliMi(k) && m > 0 ? m * k : tl;
}
