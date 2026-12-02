// ═══════════════════════════════════════════════════════════════════════════
// FÖY — ÖNCEKİ SEANS KAPANIŞI: ÇOK KAYNAKLI UZLAŞMA (8 Ekim 2026)
//
// SAHA VAKASI (Orçun, 8 Eki): ASELSAN gerçek piyasada ~%0 iken FÖY −%4,52
// gösterdi. Ölçüm (Actions job 113200835044): Yahoo 7 Ekim'in GÜNLÜK barını
// BIST'in TAMAMI için NULL döndürüyor (5/5 hisse) — 17 Tem 2026 vakasının
// aynısı. Tarih doğrulaması 6 Ekim'i doğru biçimde reddetti, ama yedek "kendi
// kaydımız" (uygulamanın dün GÜN İÇİNDE gördüğü son fiyat) kapanış değildi →
// zehirli değişim. Aynı anda İş Yatırım ve TradingView 7 Ekim kapanışını beş
// hissenin beşinde KURUŞU KURUŞUNA aynı verdi.
//
// KURAL: günlük değişimin referansı (önceki seans kapanışı) ancak EN AZ İKİ
// BAĞIMSIZ KAYNAK aynı şeyi söylüyorsa kilitlenir:
//   · Yahoo günlük barı — yalnız TARİHİ beklenen seansa eşitse aday olur
//   · İş Yatırım `OneEndeks.dayClose` — canlı seansta önceki seans kapanışı
//   · TradingView `close − change_abs` — değişim her zaman önceki kapanışa göre
// İki kaynak tutmuyorsa referans KİLİTLENMEZ: değişim gizli kalır ve bir
// sonraki turda yeniden denenir. Yanlış göstermektense göstermemek.
// Tek istisna: İş Yatırım ve TradingView İKİSİ DE hiç cevap vermediyse (ağ
// kesik / uç kapandı) tarihi doğrulanmış Yahoo barı tek başına kabul edilir —
// bu, 8 Ekim öncesinin davranışıdır; geriye gitmeyiz.
//
// Hiçbir kaynağın belgelenmiş API'si yok; ücretsiz ve anahtarsız. Biri
// değişirse uzlaşma kalan ikiyle sürer. Ölçüm: 8 Eki 10:16 TSİ, ASELS/THYAO/
// GARAN/TUPRS/KCHOL — İş Yatırım ve TradingView birebir aynı.
//
// Bu dosya fiyat YAZMAZ. Yalnız applyPriceUpdate'e verilecek (prevCloseNative,
// prevCloseSessionDate) çiftini üretir; yazma yolu tek (marketPolicy).
// ═══════════════════════════════════════════════════════════════════════════

import { getAssetMarketStatus, getPreviousSessionDate, SESSION, sonTamamlananSeans, oncekiIslemGunu } from './marketPolicy.js';

export const UZLASI_TOLERANS = 0.003;     // %0,3 — kapanışlar kuruşu kuruşuna aynı geliyor; pay yuvarlama için
const ZAMAN_ASIMI_MS = 4000;          // takılan kaynak ilk fiyat turunu uzun süre bekletmesin
const BASARISIZ_BEKLEME_MS = 60000;      // başarısız uzlaşma 60 sn içinde yeniden denenmez

const IS_YATIRIM = (k) => `https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/OneEndeks?endeks=${encodeURIComponent(k)}`;
const TRADINGVIEW = 'https://scanner.tradingview.com/turkey/scan';
// BIST kodu ↔ TradingView sembolü farklı olabilir (Darphane altın sertifikası: ALTINS1 ↔ ALTIN).
export const TV_SEMBOL = { ALTINS1: 'ALTIN' };

async function getir(fetchFn, url, init = {}) {
  const c = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const t = c ? setTimeout(() => c.abort(), ZAMAN_ASIMI_MS) : null;
  try {
    const r = await fetchFn(url, { ...init, ...(c ? { signal: c.signal } : {}) });
    if (!r || !r.ok) return null;
    return await r.json();
  } catch (_) {
    return null;
  } finally {
    if (t) clearTimeout(t);
  }
}

const pozitif = (v) => (typeof v === 'number' && isFinite(v) && v > 0 ? v : null);

/** İş Yatırım ham anlık kaydı: { last, dayClose } — `last` 0 ise bugün henüz işlem yok. */
export async function isYatirimAnlik(kod, fetchFn = fetch) {
  const j = await getir(fetchFn, IS_YATIRIM(kod), { headers: { Accept: 'application/json' } });
  const s = Array.isArray(j) ? j[0] : null;
  if (!s || (s.symbol && String(s.symbol).toUpperCase() !== String(kod).toUpperCase())) return null;
  const last = Number(s.last);
  return { last: pozitif(last), dayClose: pozitif(Number(s.dayClose)) };
}

/** İş Yatırım: canlı seansta `dayClose` önceki seansın kapanışıdır. */
export async function isYatirimOncekiKapanis(kod, fetchFn = fetch) {
  return (await isYatirimAnlik(kod, fetchFn))?.dayClose ?? null;
}

/** TradingView ham anlık kaydı: { close, degisim } — değişim, `close`un ait olduğu seansın önceki kapanışına göredir. */
export async function tradingViewAnlik(kod, fetchFn = fetch) {
  const sembol = `BIST:${TV_SEMBOL[String(kod).toUpperCase()] ?? String(kod).toUpperCase()}`;
  const j = await getir(fetchFn, TRADINGVIEW, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ symbols: { tickers: [sembol] }, columns: ['close', 'change_abs'] }),
  });
  const d = Array.isArray(j?.data) ? j.data.find((x) => x?.s === sembol)?.d : null;
  if (!Array.isArray(d)) return null;
  const close = Number(d[0]), deg = Number(d[1]);
  if (!pozitif(close) || !isFinite(deg)) return null;
  return { close, degisim: deg };
}

/** TradingView: önceki kapanış = son − mutlak değişim (ikisi aynı gecikmeyle gelir). */
export async function tradingViewOncekiKapanis(kod, fetchFn = fetch) {
  const t = await tradingViewAnlik(kod, fetchFn);
  return t ? pozitif(Math.round((t.close - t.degisim) * 10000) / 10000) : null;
}

// ═══ YAHOO'DA OLMAYAN BIST KAĞITLARI (8 Ekim 2026) ═══════════════════════════
// Darphane altın sertifikası (ALTINS1) BIST Kıymetli Madenler pazarında işlem
// görür; Yahoo onu hiç tanımaz (arama 0, fiyat 404 — Actions job 113183596585).
// Orçun: "Altın sertifikasını mutlaka varlıklara ekleyelim … Borsa İstanbul
// kategorisinde olmalı … önerdiğin güvenlik tedbirini onaylıyorum."
// Gram altından TÜRETİLMEZ: piyasa fiyatı 0,01 gram karşılığından %33'e kadar
// sapabiliyor (8 Eki: %7,6 primli).
export const YAHOO_DISI_BIST = new Set(['ALTINS1']);

/**
 * Yahoo dışı BIST kağıdı için fetchStockPrice ile AYNI biçimde sonuç.
 *   fiyat          : İş Yatırım `last` (bugün işlem olduysa), yoksa TradingView `close`
 *   önceki kapanış : YALNIZ CANLI SEANSTA — İş Yatırım `dayClose` ile TradingView'in
 *                    söylediği önceki kapanış UZLAŞIRSA; tarihi takvimden.
 * Seyrek işlem: sertifika bugün henüz işlem görmediyse (İş `last` = 0) TradingView'in
 * `close`u DÜNKÜ kapanıştır (değişimi de dünkü değişimdir); işlem gördüyse dünkü
 * kapanış `close − change_abs`dir. Ayrım İş Yatırım'ın `last`ına göre yapılır.
 * TradingView gecikmeli kalıp bugünkü işlemi henüz görmediyse iki değer ayrışır →
 * önceki kapanış null, referans o tur kilitlenmez (yanlış değil, eksik).
 *
 * NEDEN YALNIZ CANLI SEANS: kaynakların anlamı 8 Eki'de yalnız 09:52 ve 10:16'da
 * ölçüldü. Gece yarısından sonra İş Yatırım'ın `dayClose`unu ne zaman devirdiği
 * bilinmiyor; devirmeden önce iki kaynak ÖNCEKİ GÜNÜN kapanışında uzlaşıp bunu
 * "dünün kapanışı" diye etiketleyebilirdi — açılış öncesinde politika o değeri
 * cari fiyat olarak yazar (applyPriceUpdate 1b). Ölçülmemiş saatte tarihli kapanış
 * verilmez: fiyat son görülen değerde kalır, değişim zaten gizlidir.
 */
export async function yahooDisiBistFiyati(kod, { nowMs = Date.now(), fetchFn = fetch } = {}) {
  const [isY, tv] = await Promise.all([isYatirimAnlik(kod, fetchFn), tradingViewAnlik(kod, fetchFn)]);
  const fiyat = isY?.last ?? tv?.close ?? null;
  if (!pozitif(fiyat)) return null;

  const asset = { type: 'BIST' };
  const canli = getAssetMarketStatus(asset, nowMs).session === SESSION.LIVE;
  let tvOnceki = null;
  if (canli && tv && isY) tvOnceki = isY.last ? Math.round((tv.close - tv.degisim) * 10000) / 10000 : tv.close;
  const u = canli
    ? uzlas([{ kaynak: 'isyatirim', deger: isY?.dayClose }, { kaynak: 'tradingview', deger: tvOnceki }])
    : null;
  const onceki = u ? Math.round(u.deger * 10000) / 10000 : null;
  const tarih = onceki != null ? getPreviousSessionDate(asset, nowMs) : null;

  // ── KAPALI SEANS (18 Kas 2026, ölçüm growth/olcum/altins1.json: 17 Kas 09:13 · 22:40 ·
  // 18 Kas 00:13 · 05:46 TSİ). TradingView kapalıyken HEP son kapanışı ve o seansın
  // değişimini veriyor (önceki = close − change). İş Yatırım `last` = son kapanış;
  // `dayClose` gece 00:13–05:46 arasında devrediyor (önce önceki, sonra son kapanış).
  // Son kapanış: İş `last` + TradingView `close` uzlaşmalı. Önceki: İş `dayClose` henüz
  // devretmediyse (≠ last) TradingView ile uzlaşmalı; devrettiyse TradingView (ölçülen
  // dört okumada da tutarlı). Tarihler takvimden; politika yine doğrular.
  const st = getAssetMarketStatus(asset, nowMs).session;
  if (st === SESSION.CLOSED || st === SESSION.PRE_OPEN) {
    const son = uzlas([{ kaynak: 'isyatirim', deger: isY?.last }, { kaynak: 'tradingview', deger: tv?.close }]);
    const sonGun = son ? sonTamamlananSeans(asset, nowMs) : null;
    if (son && sonGun) {
      const sonK = Math.round(son.deger * 10000) / 10000;
      const tvOnc = tv ? pozitif(Math.round((tv.close - tv.degisim) * 10000) / 10000) : null;
      let onc = null;
      if (isY?.dayClose && Math.abs(isY.dayClose - isY.last) / isY.last > UZLASI_TOLERANS) {
        const u2 = uzlas([{ kaynak: 'isyatirim', deger: isY.dayClose }, { kaynak: 'tradingview', deger: tvOnc }]);
        onc = u2 ? Math.round(u2.deger * 10000) / 10000 : null;
      } else {
        onc = tvOnc;
      }
      return {
        priceTRY: sonK, priceOriginal: sonK, currency: 'TRY',
        previousClose: sonK, previousCloseOriginal: sonK, previousCloseSessionDate: sonGun,
        oncekiKapanisOriginal: onc, oncekiKapanisSessionDate: onc != null ? oncekiIslemGunu('BIST', sonGun) : null,
        fxRate: 1,
      };
    }
  }

  return {
    priceTRY: fiyat, priceOriginal: fiyat, currency: 'TRY',
    previousClose: onceki, previousCloseOriginal: onceki,
    previousCloseSessionDate: tarih, fxRate: 1,
  };
}

/**
 * Saf uzlaşma: adaylar [{kaynak, deger}] → en büyük "birbirini tutan" grup.
 * En az `enAz` kaynak aynı değeri (tolerans içinde) söylemiyorsa null.
 * Dönen değer grubun ortancasıdır.
 */
export function uzlas(adaylar, { tol = UZLASI_TOLERANS, enAz = 2 } = {}) {
  const gecerli = (adaylar || []).filter((a) => pozitif(a?.deger));
  let enIyi = [];
  for (const a of gecerli) {
    const grup = gecerli.filter((b) => Math.abs(b.deger - a.deger) / a.deger <= tol);
    if (grup.length > enIyi.length) enIyi = grup;
  }
  if (enIyi.length < enAz) return null;
  const s = enIyi.map((x) => x.deger).sort((x, y) => x - y);
  const orta = s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2;
  return { deger: orta, kaynaklar: enIyi.map((x) => x.kaynak).sort() };
}

const onbellek = new Map();   // `${kod}|${beklenen}` → { sonuc, ts }
export function _onbellegiSifirla() { onbellek.clear(); }

/**
 * BIST önceki seans kapanışı — uzlaşmalı.
 *   yahoo    : { close, date } — fetchStockPrice'ın verdiği (tarihli) bar
 *   beklenen : takvimden beklenen önceki seans (getPreviousSessionDate)
 * Döner: { close, date: beklenen, kaynaklar } ya da null (kilitleme).
 * Başarılı sonuç seans boyunca önbellekte kalır — referans seansta bir kez kilitlenir.
 */
export async function bistOncekiKapanis(kod, { yahoo = null, beklenen, fetchFn = fetch, nowMs = Date.now() } = {}) {
  if (!kod || !beklenen) return null;
  const anahtar = `${String(kod).toUpperCase()}|${beklenen}`;
  const eski = onbellek.get(anahtar);
  if (eski && (eski.sonuc || nowMs - eski.ts < BASARISIZ_BEKLEME_MS)) return eski.sonuc;

  const [isY, tv] = await Promise.all([
    isYatirimOncekiKapanis(kod, fetchFn),
    tradingViewOncekiKapanis(kod, fetchFn),
  ]);
  const yahooAday = yahoo && yahoo.date === beklenen ? pozitif(Number(yahoo.close)) : null;

  let sonuc = null;
  const u = uzlas([
    { kaynak: 'yahoo', deger: yahooAday },
    { kaynak: 'isyatirim', deger: isY },
    { kaynak: 'tradingview', deger: tv },
  ]);
  if (u) sonuc = { close: Math.round(u.deger * 10000) / 10000, date: beklenen, kaynaklar: u.kaynaklar };
  // Dış kaynakların İKİSİ DE sessizse: 8 Ekim öncesi davranış (tarihi doğrulanmış Yahoo barı).
  else if (yahooAday && isY == null && tv == null) sonuc = { close: yahooAday, date: beklenen, kaynaklar: ['yahoo'] };

  onbellek.set(anahtar, { sonuc, ts: nowMs });
  return sonuc;
}
