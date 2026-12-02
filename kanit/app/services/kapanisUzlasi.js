// ═══════════════════════════════════════════════════════════════════════════
// FÖY — YAHOO'DA OLMAYAN BIST KÂĞIDI: ALTIN SERTİFİKASI (ALTINS1)
//
// GEÇMİŞ (8 Eki – 2 Ara 2026): bu dosya BIST'in tamamında önceki seans kapanışını
// üç kaynağın (Yahoo · İş Yatırım · TradingView) uzlaşmasıyla kilitliyordu (ASELSAN
// −%4,52 vakası) ve ALTINS1'in fiyatını İş Yatırım + TradingView uzlaşmasından alıyordu;
// geçmişi açık arşivimizden (foy-fon-updater-/gecmis/ALTINS1.json) geliyordu.
//
// VERİ LİSANSI FAZ 1 (3 Ara 2026). Orçun, 2 Ara: "Kapanış fiyatını iki kaynaktan
// karşılaştırmak için kullandığımız TradingView ve iş yatırım bağlantılarını çıkaralım.
// Uygulama 8 Ekim öncesinde olduğu gibi tek kaynakta çalışsın." + "Altın sertifikası
// şimdilik kalmaya devam etsin." Tuna 2 Ara 12:53Z: İş Yatırım YALNIZ ALTINS1 için,
// güncel VE geçmiş fiyatta kalır (açık arşiv yerine telefonun kendi isteği).
//   · Hisselerde uzlaşma YOK: tarihi doğrulanmış Yahoo barı tek başına (8 Eki öncesi).
//     Bar yoksa değişim gizli kalır — politika yanlış değeri kilitlemez (marketPolicy).
//   · TradingView hiçbir yerde çağrılmaz.
//   · ALTINS1: fiyat ve önceki kapanış İş Yatırım `OneEndeks`; geçmiş İş Yatırım
//     `ChartData IndexHistoricalAll` (ölçüm foy-fon-updater- claude/faz1-kanit: arşivdeki
//     32 günün 32'si kuruşu kuruşuna aynı).
//
// Gram altından TÜRETİLMEZ: piyasa fiyatı 0,01 gram karşılığından %7–20 sapıyor.
// Bu dosya fiyat YAZMAZ; yazma yolu tek (marketPolicy.applyPriceUpdate).
// ═══════════════════════════════════════════════════════════════════════════

import { getAssetMarketStatus, getPreviousSessionDate, SESSION, sonTamamlananSeans, oncekiIslemGunu } from './marketPolicy.js';

const ZAMAN_ASIMI_MS = 8000;          // OneEndeks ilk istekte ~10 sn sürebiliyor (ölçüm); tur takılmasın
const BASARISIZ_BEKLEME_MS = 5 * 60 * 1000;

const IS_YATIRIM = (k) => `https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/OneEndeks?endeks=${encodeURIComponent(k)}`;
const IS_YATIRIM_GECMIS = (k, bas, bit) => 'https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/ChartData.aspx/IndexHistoricalAll' +
  `?period=1440&from=${bas}000000&to=${bit}235959&endeks=${encodeURIComponent(k)}`;

// Darphane altın sertifikası BIST Kıymetli Madenler pazarında işlem görür; Yahoo onu
// tanımaz (arama 0, fiyat 404 — Actions job 113183596585).
export const YAHOO_DISI_BIST = new Set(['ALTINS1']);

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
const yuvarla4 = (v) => Math.round(v * 10000) / 10000;
const trGun = (ms) => new Date(ms + 3 * 3600000).toISOString().slice(0, 10);

/** İş Yatırım ham anlık kaydı: { last, dayClose } — `last` 0 ise bugün henüz işlem yok. */
export async function isYatirimAnlik(kod, fetchFn = fetch) {
  const j = await getir(fetchFn, IS_YATIRIM(kod), { headers: { 'User-Agent': 'Mozilla/5.0', Accept: 'application/json' } });
  const s = Array.isArray(j) ? j[0] : null;
  if (!s || (s.symbol && String(s.symbol).toUpperCase() !== String(kod).toUpperCase())) return null;
  return { last: pozitif(Number(s.last)), dayClose: pozitif(Number(s.dayClose)) };
}

// ── GEÇMİŞ (günlük kapanış) ───────────────────────────────────────────────
// TSİ günü başına bir kez; istenen başlangıç önbellektekinden eskiyse yeniden.
const gecmisOnbellek = new Map();   // kod → { gun, basMs, daily, ts } | { soz, basMs }
export function _onbellegiSifirla() { gecmisOnbellek.clear(); }

/**
 * { 'YYYY-MM-DD': kapanış } | null. Bugünün (bitmemiş) barı GİRMEZ — eski arşiv de
 * yalnız tamamlanmış seansları tutuyordu.
 */
export async function altinSertifikasiGecmisi(kod, { baslangicMs = null, nowMs = Date.now(), fetchFn = fetch } = {}) {
  const k = String(kod || '').trim().toUpperCase();
  if (!YAHOO_DISI_BIST.has(k)) return null;
  const bugun = trGun(nowMs);
  const istenen = Math.min(baslangicMs ?? nowMs - 400 * 86400000, nowMs - 400 * 86400000);
  const e = gecmisOnbellek.get(k);
  if (e?.soz && e.basMs <= istenen) return e.soz;
  if (e?.daily && e.gun === bugun && e.basMs <= istenen) return e.daily;
  if (e && !e.soz && !e.daily && e.gun === bugun && e.basMs <= istenen && nowMs - e.ts < BASARISIZ_BEKLEME_MS) return null;

  const soz = (async () => {
    const j = await getir(fetchFn, IS_YATIRIM_GECMIS(k, trGun(istenen).replace(/-/g, ''), bugun.replace(/-/g, '')),
      { headers: { 'User-Agent': 'Mozilla/5.0', Accept: 'application/json' } });
    const daily = {};
    for (const n of Array.isArray(j?.data) ? j.data : []) {
      if (!Array.isArray(n)) continue;
      const g = trGun(Number(n[0]));
      const v = pozitif(Number(n[1]));
      if (v && g < bugun) daily[g] = v;
    }
    const dolu = Object.keys(daily).length > 0;
    gecmisOnbellek.set(k, dolu ? { gun: bugun, basMs: istenen, daily, ts: nowMs }
                               : (e?.daily ? e : { gun: bugun, basMs: istenen, daily: null, ts: nowMs }));
    return dolu ? daily : (e?.daily ?? null);
  })();
  gecmisOnbellek.set(k, { soz, basMs: istenen, ts: nowMs });
  return soz;
}

/**
 * Yahoo dışı BIST kâğıdı için fetchStockPrice ile AYNI biçimde sonuç — tek kaynak İş Yatırım.
 *   CANLI SEANS: fiyat `last` (bugün işlem yoksa `dayClose` = önceki seans kapanışı, değişim %0);
 *                önceki kapanış `dayClose`, tarihi takvimden.
 *   KAPALI / AÇILIŞ ÖNCESİ: son kapanış `last`. Önceki seans kapanışı: `dayClose` henüz
 *                devretmediyse (≠ last) o; devrettiyse (gece 00:13–05:46 arası ölçüldü)
 *                İş Yatırım geçmişinden o günün kapanışı. Tarihler takvimden; politika doğrular.
 *   AKŞAM (seans sonrası): fiyat günün son işlemi, tarihli kapanış yok (bugünkü davranış).
 * İş Yatırım cevap vermezse null — uygulama son bilinen fiyatla kalır.
 */
export async function yahooDisiBistFiyati(kod, { nowMs = Date.now(), fetchFn = fetch } = {}) {
  const isY = await isYatirimAnlik(kod, fetchFn);
  if (!isY) return null;
  const asset = { type: 'BIST' };
  const st = getAssetMarketStatus(asset, nowMs).session;

  if (st === SESSION.CLOSED || st === SESSION.PRE_OPEN) {
    const son = isY.last ?? null;
    const sonGun = son ? sonTamamlananSeans(asset, nowMs) : null;
    if (son && sonGun) {
      const sonK = yuvarla4(son);
      const oncGun = oncekiIslemGunu('BIST', sonGun);
      let onc = null;
      // Devretmemiş `dayClose` önceki seansın kapanışıdır. Eşitse ya devretmiştir ya da fiyat
      // gün boyu kıpırdamamıştır — iki durumda da geçmişteki o günün kapanışı doğru cevaptır.
      if (isY.dayClose && Math.abs(isY.dayClose - son) > 1e-9) onc = yuvarla4(isY.dayClose);
      else if (oncGun) {
        const g = await altinSertifikasiGecmisi(kod, { nowMs, fetchFn });
        onc = pozitif(g?.[oncGun]) ? yuvarla4(g[oncGun]) : null;
      }
      return {
        priceTRY: sonK, priceOriginal: sonK, currency: 'TRY',
        previousClose: sonK, previousCloseOriginal: sonK, previousCloseSessionDate: sonGun,
        oncekiKapanisOriginal: onc, oncekiKapanisSessionDate: onc != null ? oncGun : null,
        fxRate: 1,
      };
    }
  }

  const fiyat = isY.last ?? isY.dayClose ?? null;
  if (!pozitif(fiyat)) return null;
  const canli = st === SESSION.LIVE;
  const onceki = canli && isY.dayClose ? yuvarla4(isY.dayClose) : null;
  return {
    priceTRY: fiyat, priceOriginal: fiyat, currency: 'TRY',
    previousClose: onceki, previousCloseOriginal: onceki,
    previousCloseSessionDate: onceki != null ? getPreviousSessionDate(asset, nowMs) : null, fxRate: 1,
  };
}
