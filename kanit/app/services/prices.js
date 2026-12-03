// ─── FİYAT SERVİSLERİ ────────────────────────────────────────
// Binance (Kripto) · Yahoo Finance (Hisse, Emtia, Döviz) · TEFAS (Fon)
//
// Bu dosya SAF VERİ KATMANIDIR. Seans/takvim politikası services/marketPolicy.js'tedir.
import { getAssetMarketStatus, SESSION, getTRParts, getETParts, sonTamamlananSeans, oncekiIslemGunu, getPreviousSessionDate } from './marketPolicy.js';
import { YAHOO_DISI_BIST, yahooDisiBistFiyati, altinSertifikasiGecmisi } from './kapanisUzlasi.js';
import { fonGecmisi, gecmisKirp } from './tefasDogrudan.js';
// Tarihsel katman (historicalPrices.js) yalnız bu dosyadan beslenir — küme ve fon/sertifika
// geçmiş kaynakları (faz 1) buradan geçer.
export { YAHOO_DISI_BIST, fonGecmisi, gecmisKirp, altinSertifikasiGecmisi };

// ── USD'DEN ÇEVRİLEN TL FİYATIN YUVARLANMASI (7 Kas 2026) ──────────────
// 100 TL ve üstü kuruş (2 hane); altında 6 anlamlı hane. ESKİDEN her yerde 2 hane
// vardı: PEPE/SHIB/BONK gibi 0,005 TL'nin altındaki paralar 0'a yuvarlanıyor, o
// varlığın geçmiş serisi "yok" sayılıyordu. Kapsam kuralı yüzünden bir varlığın
// serisi yoksa TÜM grafik arşivsiz kalıyor, yalnız uygulamanın açıldığı günler
// çiziliyordu (Orçun'un iPad'i, 7 Kas: 30G'de 7 nokta). Canlı fiyat 21 Eki'de
// aynı kuralla düzeltilmişti (marketPolicy.roundTL); geçmiş ve ay başı yolları
// geride kalmıştı. Tek kural burada; üç yol da bunu kullanır.
export function usdTLYuvarla(v) {
  if (!(typeof v === 'number') || !isFinite(v)) return v;
  return Math.abs(v) >= 100 ? Math.round(v * 100) / 100 : Number(v.toPrecision(6));
}

// TR gece yarısının GERÇEK UTC ms karşılığı — cihazın saat dilimi ne olursa olsun.
// Önceden `new Date(); setHours(0,0,0,0)` kullanılıyordu; bu cihaz gece yarısıdır,
// TR gece yarısı değil. Türkiye dışındaki cihazda günlük referans yanlış bardan
// okunuyordu.
function trMidnightMs(nowMs = Date.now()) {
  const [y, m, d] = getTRParts(nowMs).dateStr.split('-').map(Number);
  return Date.UTC(y, m - 1, d, 0, 0, 0) - 3 * 3600000; // TR 00:00 = UTC 21:00 (önceki gün)
}

// ── Ortak fetch helper — timeout + HTTP durum kontrolü ────────
// Önceden: çıplak fetch() + res.json(), ne zaman aşılacağı (hang) ne de
// 4xx/5xx hata gövdesinin sessizce parse edilmesi kontrol ediliyordu.
// Bir Yahoo/Binance isteği asılı kalırsa tüm updateAllPrices döngüsü
// bloke olabiliyordu; bozuk/hata JSON'u da fark edilmeden geçebiliyordu.
// TARAYICI KİMLİĞİ — 23 çağrının hepsi için tek yerde.
//
// 7 Eylül 2026'da ölçüldü: Yahoo, tarayıcı olmayan User-Agent'lara **429
// "Edge: Too Many Requests"** dönüyor. Aynı URL, yalnız başlık farkı:
//   curl/8.0.1 → 429     ·     Mozilla/5.0 → 200
//
// O gün 23 fetchJson çağrısının 8'i UA gönderiyordu (hisse yolu), 15'i
// göndermiyordu (emtia, USD/TRY, EUR/TRY, diğer dövizler, fon geçmişi, ay başı
// fiyatları, Binance, TEFAS, Gist). Uygulamanın kendi UA'sı (okhttp/CFNetwork)
// o gün geçiyordu, yani sahada arıza YOKTU — ama Yahoo kuralı sıkarsa 15 çağrı
// ölür, 8'i çalışmaya devam ederdi: "hisselerim güncel ama altınım donuk" gibi
// SESSİZ VE KISMİ bir arıza. Teşhisi en zor tür.
//
// Varsayılan burada; çağrı kendi header'ını geçerse o ezer (spread sırası).
// Yeni yazılacak her çağrı da otomatik korunur — asıl kazanç bu.
//
// `Accept` BİLEREK eklenmedi: dört kaynağın tamamı farklı içerik tipi
// döndürebilir, gereksiz risk. Dördü de canlı test edildi (bkz. commit).
async function fetchJson(url, options = {}, timeoutMs = 8000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      ...options,
      headers: { 'User-Agent': 'Mozilla/5.0', ...(options.headers || {}) },
      signal: controller.signal,
    });
    if (!res.ok) return null; // 4xx/5xx — bozuk veri gövdesini parse etmeye çalışma
    return await res.json();
  } catch (e) {
    return null; // timeout (abort) veya ağ hatası
  } finally {
    clearTimeout(timer);
  }
}

// ── KRİPTO (Binance API — ücretsiz, key gerektirmez) ─────────
// USDT paritesi kullanılır, USD/TRY ile çevrilir.
//
// İKİ KAYNAK: api.binance.com birincil; başarısız olursa Binance'in resmî
// salt-piyasa-verisi ucu data-api.binance.vision denenir. Her ikisi de kimlik
// doğrulaması gerektirmez (binance-spot-api-docs/faqs/market_data_only.md).
// Coğrafi engelleme, bölgesel kesinti veya tek uçtaki 5xx durumunda kripto
// tamamen sessizleşmesin diye.
const BINANCE_HOSTS = [
  'https://api.binance.com',
  'https://data-api.binance.vision',
];

const isDev = () => typeof __DEV__ !== 'undefined' && __DEV__;
function devLog(...args) { if (isDev()) console.log('[FÖY/Binance]', ...args); }

// ⚠️  BINANCE PARAMETRE KATILIĞI — BURAYA ASLA CACHE-BUSTER EKLEME
// Binance, tanımadığı bir sorgu parametresi görürse isteği reddeder:
//     HTTP 400 · {"code":-1104,"msg":"Not all sent parameters were read;
//                  read '4' parameter(s) but was sent '5'."}
// Yahoo bu tür parametreleri sessizce yoksayar, Binance yoksaymaz. `&_=${Date.now()}`
// eklendiği için ticker/price ve klines uçlarının İKİSİ DE tamamen kırılmıştı:
// kripto fiyatları hiç güncellenmiyor, günlük referans hiç kilitlenmiyordu.
// Binance uçları zaten gerçek zamanlıdır ve cache header'ı döndürmez —
// cache-buster'a ihtiyaç yoktur. (test/crypto.test.mjs bunu regresyona karşı korur.)
//
// Host zincirini sırayla dener. Kullanıcıya hiçbir teknik hata sızmaz —
// yalnızca geliştirme modunda konsola sembol/kaynak/durum/fallback sonucu yazılır.
async function fetchBinance(path, ctx = '') {
  const attempts = [];
  for (let i = 0; i < BINANCE_HOSTS.length; i++) {
    const host = BINANCE_HOSTS[i];
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    try {
      // Binance kendi çok-kaynaklı yolunu kullanıyor, fetchJson'dan GEÇMİYOR —
      // bu yüzden tarayıcı kimliği burada AYRICA verilmeli. (İlk düzeltmede
      // atlanmıştı; davranışsal test yakaladı, yapısal test kaçırırdı.)
      const res = await fetch(host + path, {
        headers: { 'User-Agent': 'Mozilla/5.0' },
        signal: controller.signal,
      });
      if (!res.ok) {
        attempts.push(`${host} → HTTP ${res.status}`);
        continue;
      }
      const json = await res.json();
      if (i > 0) devLog(`${ctx}: FALLBACK BAŞARILI`, { kaynak: host, denemeler: attempts });
      return json;
    } catch (e) {
      attempts.push(`${host} → ${e?.name === 'AbortError' ? 'timeout (8sn)' : (e?.message || 'ağ hatası')}`);
    } finally {
      clearTimeout(timer);
    }
  }
  devLog(`${ctx}: TÜM KAYNAKLAR BAŞARISIZ`, { denemeler: attempts });
  return null;
}
// BIST KOD DEĞİŞİKLİKLERİ (1.7.3 madde 6, 21 Eki 2026; ölçüm Actions 39594515436,
// scripts/bist-kod-oku.mjs): bu kodlar Yahoo'da 404 veriyordu. Şirketlerin yeni
// kodu Yahoo meta adıyla doğrulandı. Kayıt (ad) değişmez; eski adla kaydedilmiş
// varlığın fiyatı yeni koddan okunur (MATIC→POLUSDT deseni).
// KERVT'nin Yahoo'da karşılığı bulunamadı → takma ad YOK (tahmin edilmez).
export const BIST_YAHOO_TAKMA = {
  'ASELSA': 'ASELS',  // listede ASELS'in yanlış kopyasıydı
  'KOZAL':  'TRALT',  // Türk Altın İşletmeleri
  'KOZAA':  'TRMET',  // TR Anadolu Metal Madencilik
  'IPEKE':  'TRENJ',  // İpek Doğal Enerji
  'VESTEL': 'VESTL',  // Vestel Elektronik (doğru kod hep VESTL'di)
};

// Kayıtlı BIST adından borsadaki güncel kod (İş Yatırım / TradingView de bunu tanır).
export function bistGuncelKod(ad) {
  const s = String(ad || '').trim().replace(/\.IS$/i, '').toUpperCase();
  return BIST_YAHOO_TAKMA[s] || s;
}
// BIST adından Yahoo sembolü. Tüm BIST Yahoo çağrıları buradan geçer.
export const bistYahooSembol = (ad) => bistGuncelKod(ad) + '.IS';

// MATIC ve FTM Binance'te durdu (BREAK; 21 Eki 2026 ölçümü, Actions 39589769656):
// ticker donmuş eski fiyatı veriyordu → değer ~4× / ~12× şişik görünüyordu. Ağlar
// 1'e 1 takasla POL ve S'ye geçti; kayıt (ad) değişmez, fiyat halefin çiftinden
// okunur (Orçun: "POL ve S fiyatıyla göster").
export const BINANCE_SYMBOLS = {
  'BTC':'BTCUSDT','ETH':'ETHUSDT','BNB':'BNBUSDT','SOL':'SOLUSDT',
  'ADA':'ADAUSDT','XRP':'XRPUSDT','DOGE':'DOGEUSDT','DOT':'DOTUSDT',
  'AVAX':'AVAXUSDT','MATIC':'POLUSDT','LINK':'LINKUSDT',
  'UNI':'UNIUSDT','ATOM':'ATOMUSDT','LTC':'LTCUSDT','BCH':'BCHUSDT',
  'ALGO':'ALGOUSDT','XLM':'XLMUSDT','VET':'VETUSDT','FIL':'FILUSDT',
  'THETA':'THETAUSDT','TRX':'TRXUSDT','ETC':'ETCUSDT',
  'MANA':'MANAUSDT','SAND':'SANDUSDT','AXS':'AXSUSDT',
  'NEAR':'NEARUSDT','FTM':'SUSDT','ONE':'ONEUSDT','HBAR':'HBARUSDT',
  'EGLD':'EGLDUSDT',
  // 1.7.3 (21 Eki 2026, Orçun onayı) — Binance'te TRADING ölçülen 21 para
  'POL':'POLUSDT','S':'SUSDT','SUI':'SUIUSDT','PEPE':'PEPEUSDT','SHIB':'SHIBUSDT',
  'BONK':'BONKUSDT','WLD':'WLDUSDT','HYPE':'HYPEUSDT','ENA':'ENAUSDT','ARB':'ARBUSDT',
  'OP':'OPUSDT','INJ':'INJUSDT','TAO':'TAOUSDT','AAVE':'AAVEUSDT','ZEC':'ZECUSDT',
  'TIA':'TIAUSDT','FET':'FETUSDT','ONDO':'ONDOUSDT','APT':'APTUSDT','RENDER':'RENDERUSDT',
  'ICP':'ICPUSDT',
  // 1.7.6 (12 Kas 2026) — altına bağlı paralar (1 ons altın), Binance'te TRADING ölçüldü
  'XAUT':'XAUTUSDT','PAXG':'PAXGUSDT',
};

export async function fetchCryptoPrices(symbols) {
  try {
    const usdTry = await fetchUsdTry();
    const result = {};
    await Promise.all(symbols.map(async sym => {
      const up = sym.toUpperCase();
      const binanceSym = BINANCE_SYMBOLS[up];
      if (!binanceSym) { devLog(`${up}: BINANCE_SYMBOLS eşleşmesi yok`); return; }
      const data = await fetchBinance(
        `/api/v3/ticker/price?symbol=${binanceSym}`,
        `ticker ${up}`
      );
      const price = parseFloat(data?.price);
      if (price > 0 && isFinite(price)) result[up] = price * usdTry;
      else devLog(`${up}: fiyat alınamadı (yanıt geçersiz)`);
    }));
    return result;
  } catch (e) {
    devLog('fetchCryptoPrices beklenmedik hata:', e?.message);
    return {};
  }
}

// ── DÖVİZ ────────────────────────────────────────────────────
export const CURRENCY_SYMBOLS = {
  'USD':'USDTRY=X','EUR':'EURTRY=X','GBP':'GBPTRY=X',
  'CHF':'CHFTRY=X','JPY':'JPYTRY=X','CAD':'CADTRY=X',
  'AUD':'AUDTRY=X','NOK':'NOKTRY=X','SEK':'SEKTRY=X',
  'DKK':'DKKTRY=X','CNY':'CNYTRY=X','SAR':'SARTRY=X',
  'AED':'AEDTRY=X','KWD':'KWDTRY=X','QAR':'QARTRY=X',
  'RUB':'RUBTRY=X',
};

let usdTryCache = null;
let usdTryCacheTime = 0;

// Ağ yokken ve önbellek boşken döndürülen SABİT yedek kur. Bir "cevap" DEĞİLDİR;
// fiyat tazeliği sayımı bunu gerçek kur saymaz (services/fiyatTazeligi.js).
export const USDTRY_YEDEK = 38.5;

// GERÇEK kur: canlı ya da önbellekteki. Hiçbiri yoksa null — yedek ASLA dönmez.
// TL'ye çevrilip KAYDEDİLEN her fiyat (hisse, emtia, çapraz döviz) bunu kullanır:
// sabit 38,5 ile hesaplanan fiyat %21 düşük olur ve Varlık Ekle'de maliyet
// tabanına kalıcı yazılırdı.
export async function fetchUsdTryGercek() {
  const now = Date.now();
  if (usdTryCache && now - usdTryCacheTime < 60000) return usdTryCache;
  try {
    const data  = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/USDTRY=X?interval=1d&range=1d&_=${Date.now()}`);
    const price = data?.chart?.result?.[0]?.meta?.regularMarketPrice;
    if (price) { usdTryCache = price; usdTryCacheTime = now; }
  } catch (e) { /* önbellek ya da null */ }
  return usdTryCache || null;
}

// Geriye dönük: gerçek kur yoksa sabit yedek. Görüntü/ara hesaplar içindir;
// kaydedilen TL fiyat için `fetchUsdTryGercek` kullanılır.
export async function fetchUsdTry() {
  return (await fetchUsdTryGercek()) || USDTRY_YEDEK;
}

// ── GECE YARISI DEĞERİ (8 Eki 2026 — altın sapması) ──────────────────────
// Emtia/döviz/kripto günlük değişiminin referansı TR 00:00'daki fiyattır.
// İki kusur ölçüldü (Actions job 113297158431 / 113298208632):
//  ① Referans fiyat TL'ye GECE YARISI kuruyla değil, uygulamanın referansı
//     kilitlediği ANDAKİ kurla çevriliyordu → gece yarısından o ana kadarki
//     kur hareketi günlük değişime hiç girmiyordu (gram altında "kur dahil"
//     kararına rağmen). 8 Eki'de 0,04 puan; kur oynak günde daha fazla.
//  ② Gece yarısı tek bir 5 dk'lık bardan okunuyordu; TL çaprazları o saatte
//     ince işlem görüyor ve 5 dakikada %0,15 sıçrıyor (EURTRY 21:05→21:10Z).
// ÇÖZÜM: gece yarısının ±10 dk'sında BİTEN barların ortancası (yoksa en yakın
// bar — eski davranış) ve referansın TL'ye o anın kuruyla çevrilmesi.
// `ts` saniye, bar başlangıcı; bar 5 dk sürer.
export function geceYarisiDegeri(timestamps, closes, midnightMs, barMs = 300000) {
  if (!Array.isArray(timestamps) || !Array.isArray(closes)) return null;
  const pencere = [];
  let enYakin = null, md = Infinity;
  for (let i = 0; i < timestamps.length; i++) {
    const c = closes[i];
    if (c == null || !(c > 0)) continue;
    const bitis = timestamps[i] * 1000 + barMs;
    if (Math.abs(bitis - midnightMs) <= 10 * 60000) pencere.push(c);
    const fark = Math.abs(timestamps[i] * 1000 - midnightMs);
    if (fark < md) { md = fark; enYakin = c; }
  }
  if (pencere.length > 0) {
    pencere.sort((a, b) => a - b);
    const o = pencere.length >> 1;
    return pencere.length % 2 ? pencere[o] : (pencere[o - 1] + pencere[o]) / 2;
  }
  return enYakin;
}

let geceKuru = null;   // { gece: midnightMs, kur }
// TR 00:00'daki USD/TRY. Bulunamazsa ya da şimdiki kurdan %3'ten fazla saparsa
// (bozuk bar) canlı kura düşer — eski davranış.
export async function fetchGeceYarisiUsdTry(nowMs = Date.now()) {
  const gece = trMidnightMs(nowMs);
  if (geceKuru && geceKuru.gece === gece) return geceKuru.kur;
  const simdi = await fetchUsdTry();
  try {
    const data = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/USDTRY=X?interval=5m&range=2d&_=${Date.now()}`);
    const r = data?.chart?.result?.[0];
    const kur = geceYarisiDegeri(r?.timestamp, r?.indicators?.quote?.[0]?.close, gece);
    if (kur > 0 && simdi > 0 && Math.abs(kur / simdi - 1) <= 0.03) {
      geceKuru = { gece, kur };
      return kur;
    }
  } catch (e) { /* canlı kura düş */ }
  return simdi;
}
export function _resetGeceKuru() { geceKuru = null; }

let eurTryCache = null, eurTryCacheTime = 0;
// Gerçek EUR/TRY ya da null (yedek YOK). Kayda yazılan TL tutarlar içindir
// (services/girisTutari.js — 9 Eki); `fetchUsdTryGercek` ile aynı desen.
export async function fetchEurTryGercek() {
  const now = Date.now();
  if (eurTryCache && now - eurTryCacheTime < 60000) return eurTryCache;
  try {
    const data  = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/EURTRY=X?interval=1d&range=1d&_=${Date.now()}`);
    const price = data?.chart?.result?.[0]?.meta?.regularMarketPrice;
    if (price) { eurTryCache = price; eurTryCacheTime = now; }
  } catch (e) { /* önbellek ya da null */ }
  return eurTryCache || null;
}

// Geriye dönük: gerçek kur yoksa sabit yedek (davranış değişmedi).
export async function fetchEurTry() {
  return (await fetchEurTryGercek()) || 42;
}

export async function fetchCurrencyPrice(symbol) {
  const yahooSym = CURRENCY_SYMBOLS[symbol.toUpperCase()];
  if (!yahooSym) return null;
  try {
    const data  = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${yahooSym}?interval=1d&range=1d&_=${Date.now()}`);
    const price = data?.chart?.result?.[0]?.meta?.regularMarketPrice;
    if (price && price > 0) return price;

    // Yahoo direkt TRY çifti vermiyorsa USD üzerinden çapraz kur hesapla
    // Örn: CHF → CHFUSD=X × USDTRY=X
    const usdSym = symbol.toUpperCase() + 'USD=X';
    const data2  = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${usdSym}?interval=1d&range=1d&_=${Date.now()}`);
    const usdPrice = data2?.chart?.result?.[0]?.meta?.regularMarketPrice;
    if (usdPrice && usdPrice > 0) {
      const usdTry = await fetchUsdTryGercek();
      if (!usdTry) return null; // yedek kurla fiyat uydurma
      return usdPrice * usdTry;
    }
    return null;
  } catch (e) { return null; }
}

// ── EMTİA ────────────────────────────────────────────────────
export const COMMODITY_SYMBOLS = {
  // Standart altın
  'Gram Altın':           { symbol: 'GC=F', type: 'gram'       },
  'Ons Altın':            { symbol: 'GC=F', type: 'ons'        },
  'Kg Altın':             { symbol: 'GC=F', type: 'kg'         },
  'Külçe Altın':          { symbol: 'GC=F', type: 'kulce'      },
  'Has Altın':            { symbol: 'GC=F', type: 'has'        },
  // Türk altın çeşitleri
  'Çeyrek Altın':         { symbol: 'GC=F', type: 'ceyrek'     },
  'Yarım Altın':          { symbol: 'GC=F', type: 'yarim'      },
  'Tam Altın':            { symbol: 'GC=F', type: 'tam'        },
  'Ata Altın':            { symbol: 'GC=F', type: 'ata'        },
  'Cumhuriyet Altın':     { symbol: 'GC=F', type: 'cumhuriyet' },
  'Gremse Altın':         { symbol: 'GC=F', type: 'gremse'     },
  '2,5 Altın':            { symbol: 'GC=F', type: 'ikibuçuk'   },
  '5 Altın':              { symbol: 'GC=F', type: 'bes'        },
  // Bilezik
  'Bilezik, 10gr-22 ayar':         { symbol: 'GC=F', type: 'ajda'        },
  // Gümüş
  'Gram Gümüş':           { symbol: 'SI=F', type: 'gram'       },
  'Ons Gümüş':            { symbol: 'SI=F', type: 'ons'        },
  // Platin & Paladyum
  'Gram Platin':          { symbol: 'PL=F', type: 'gram'       },
  'Ons Platin':           { symbol: 'PL=F', type: 'ons'        },
  'Gram Paladyum':        { symbol: 'PA=F', type: 'gram'       },
  'Ons Paladyum':         { symbol: 'PA=F', type: 'ons'        },
  // Petrol & Enerji
  'Ham Petrol (WTI)':     { symbol: 'CL=F', type: 'varil'      },
  'Ham Petrol (Brent)':   { symbol: 'BZ=F', type: 'varil'      },
  'Doğalgaz':             { symbol: 'NG=F', type: 'mmbtu'      },
  // Sanayi metalleri
  // 1.6.8: Çinko (ZN=F = ABD 10 yıllık hazine tahvili vadelisi!) ve Nikel
  // (NI=F Yahoo'da yok) KALDIRILDI — doğru kaynak yok. Eski kayıtlar korunur,
  // otomatik fiyatlanmaz ve uyarı gösterir (services/emtiaDuzeltme.js).
  'Bakır':                { symbol: 'HG=F', type: 'libre'      },
  'Alüminyum':            { symbol: 'ALI=F',type: 'ton'        }, // metrik ton (1.6.8: 'libre' yanlıştı)
  // Tarımsal
  'Buğday':               { symbol: 'ZW=F', type: 'bushel', carpan: 0.01 },
  'Mısır':                { symbol: 'ZC=F', type: 'bushel', carpan: 0.01 },
  // ─── İNGİLİZCE İSİM EŞLEŞTİRMELERİ ───────────────────────
  'Gold (gram)':          { symbol: 'GC=F', type: 'gram'       },
  'Gold (oz)':            { symbol: 'GC=F', type: 'ons'        },
  'Gold (kg)':            { symbol: 'GC=F', type: 'kg'         },
  'Fine Gold':            { symbol: 'GC=F', type: 'has'        },
  'Quarter Gold':         { symbol: 'GC=F', type: 'ceyrek'     },
  'Half Gold':            { symbol: 'GC=F', type: 'yarim'      },
  'Full Gold':            { symbol: 'GC=F', type: 'tam'        },
  'Ata Gold':             { symbol: 'GC=F', type: 'ata'        },
  'Republic Gold':        { symbol: 'GC=F', type: 'cumhuriyet' },
  'Gremse Gold':          { symbol: 'GC=F', type: 'gremse'     },
  '2.5 Gold':             { symbol: 'GC=F', type: 'ikibuçuk'   },
  '5 Gold':               { symbol: 'GC=F', type: 'bes'        },
  'Bracelet, 10g-22k':    { symbol: 'GC=F', type: 'ajda'       },
  'Silver (gram)':        { symbol: 'SI=F', type: 'gram'       },
  'Silver (oz)':          { symbol: 'SI=F', type: 'ons'        },
  'Platinum (gram)':      { symbol: 'PL=F', type: 'gram'       },
  'Platinum (oz)':        { symbol: 'PL=F', type: 'ons'        },
  'Palladium (gram)':     { symbol: 'PA=F', type: 'gram'       },
  'Palladium (oz)':       { symbol: 'PA=F', type: 'ons'        },
  'Crude Oil (WTI)':      { symbol: 'CL=F', type: 'varil'      },
  'Crude Oil (Brent)':    { symbol: 'BZ=F', type: 'varil'      },
  'Natural Gas':          { symbol: 'NG=F', type: 'mmbtu'      },
  'Copper':               { symbol: 'HG=F', type: 'libre'      },
  'Aluminum':             { symbol: 'ALI=F',type: 'ton'        },
  'Wheat':                { symbol: 'ZW=F', type: 'bushel', carpan: 0.01 },
  'Corn':                 { symbol: 'ZC=F', type: 'bushel', carpan: 0.01 },
};

// ── EMTİA BİRİMİ (1.6.8) — "1 adet" neyi ifade ediyor? ─────────────────────
// Her ürünün miktar birimi, fiyatın geldiği kaynağın birimiyle AYNIDIR; çevrim
// katsayısı commodityUsdToTL'de sabittir. Bu fonksiyon o birimi kullanıcıya
// göstermek için tek kaynaktır (i18n: units.<kod>). YALNIZ GÖSTERİM — ürün
// modeli değil; ürün adı (kayıt kimliği) değişmez.
const EMTIA_BIRIM_KODLARI = {
  gram: 'gram', has: 'gram', ons: 'ounce', kg: 'kg', kulce: 'kg',
  ceyrek: 'piece', yarim: 'piece', tam: 'piece', ata: 'piece', cumhuriyet: 'piece',
  gremse: 'piece', 'ikibuçuk': 'piece', bes: 'piece', ajda: 'piece10g',
  libre: 'pound', ton: 'ton', varil: 'barrel', mmbtu: 'mmbtu', bushel: 'bushel',
};
export function emtiaBirimKodu(name) {
  const info = COMMODITY_SYMBOLS[name];
  return info ? (EMTIA_BIRIM_KODLARI[info.type] || null) : null;
}

// Türk altın çeşitlerinin saf altın içeriği (fiziksel ağırlık × 22/24 ayar faktörü)
// Has, kg, külçe 24 ayar — faktör uygulanmaz
// Madeni Türk altınları (çeyrek, yarım, tam, ata, cumhuriyet vb.) 22 ayardır
// USD ons fiyatını, emtia türüne göre TL birim fiyatına çeviren TEK fonksiyon.
// fetchCommodityPrice, fetchCommodityOpenPrice ve fetchMonthOpenPrice AYNI bunu
// kullanır — ay başı fiyatı ile güncel fiyat farklı formülden geçerse performans
// yanlış çıkar. İki kopya = sessiz ayrışma (bugünün defalarca tekrarlanan dersi).
// `export` NEDEN VAR: tarihsel grafik katmanı (historicalPrices.js) aynı emtia
// dönüşümünü kullanmak zorunda. Matematiği orada KOPYALAMAK yukarıdaki uyarının
// tam olarak yasakladığı şeydir. Gövde, katsayılar ve çağıranlar DEĞİŞMEDİ;
// yalnız erişim açıldı. Bit-bit özdeşlik test/integrity/historicalIsolation.test.mjs
// içinde 57 emtia × 5 girdi = 285 değer üzerinden kalıcı olarak bekçileniyor.
// ── DEĞERLİ METAL: VADELİ → SPOT BAZI ────────────────────────────────────
// ÖLÇÜLDÜ (8 Eyl 2026, 247 ms'lik tek pencere): FÖY gram altını ₺6.966,02
// gösterirken serbest piyasa ₺6.894,55 idi — +₺71,47, **+%1,04**.
// Sebep kur DEĞİL (48,452, iki Türk kaynağının kullandığıyla aynı), sabit
// DEĞİL (31,1035 → ₺0,005 fark), cache DEĞİL (kur 0 dk yaşında).
//
// Sebep: Yahoo değerli metallerde YALNIZCA VADELİ veriyor (GC=F, SI=F, PL=F,
// PA=F); Türk piyasası ise SPOT fiyatlıyor. Aynı anda ölçülen baz farkı:
//   Altın +%1,09 · Gümüş +%0,87 · Platin +%0,22 · Paladyum −%0,39
// Bu contango — taşıma maliyeti. Emtiaya özgü bir arıza değil, yapısal.
//
// TEK KAVRAM: vadeli USD fiyatını spot bazına çeviren bir ORAN (k).
//   k = spot_şimdi / vadeli_şimdi
// Bu oran cari fiyata, gün açılışı referansına, ay başına ve grafik serisine
// AYNI ŞEKİLDE uygulanır. Kritik sonuç: k hem paya hem paydaya girdiği için
// GÜNLÜK DEĞİŞİM YÜZDESİ CEBİRSEL OLARAK AYNI KALIR —
//   (vadeli_şimdi × k) / (vadeli_milat × k) = vadeli_şimdi / vadeli_milat
// yani seviye düzelirken değişim bozulmaz. Yaklaşıklık değil, özdeşlik.
//
// Petrol/doğalgaz/bakır/tahılda dokunulmaz: orada VADELİ zaten dünyada
// kotasyon referansıdır, "spot perakende TL fiyatı" diye bir şey yoktur.
const SPOT_SYMBOLS = { 'GC=F': 'XAU', 'SI=F': 'XAG', 'PL=F': 'XPT', 'PA=F': 'XPD' };

const spotCache = {};   // { [futuresSym]: { k, t } }
const SPOT_TTL = 60000; // kur cache'iyle aynı ömür

// Spot oranını verir. Kaynak yoksa/bozuksa **1 döner** → davranış bugünküyle
// birebir aynı kalır (vadeli). Yanlış fiyat göstermektense eski davranış.
export async function getSpotRatio(futuresSymbol) {
  const spotSym = SPOT_SYMBOLS[futuresSymbol];
  if (!spotSym) return 1;                     // değerli metal değil → dokunma
  const now = Date.now();
  const c = spotCache[futuresSymbol];
  if (c && now - c.t < SPOT_TTL) return c.k;
  try {
    const [spotData, futData] = await Promise.all([
      fetchJson(`https://api.gold-api.com/price/${spotSym}`),
      fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${futuresSymbol}?interval=1d&range=1d&_=${now}`),
    ]);
    const spot = Number(spotData?.price);
    const fut  = Number(futData?.chart?.result?.[0]?.meta?.regularMarketPrice);
    if (!(spot > 0) || !(fut > 0)) return c?.k ?? 1;
    const k = spot / fut;
    // MAKULLÜK KAPISI: baz normalde %±3 içindedir. Dışına çıkan bir değer
    // bozuk veri ya da sembol karışması demektir; oranı UYGULAMA.
    if (!(k > 0.90 && k < 1.10)) return c?.k ?? 1;
    spotCache[futuresSymbol] = { k, t: now };
    return k;
  } catch (e) {
    return c?.k ?? 1;                          // ağ hatası → son bilinen ya da 1
  }
}

// Yalnız test/denetim için: cache'i temizler.
export function _resetSpotCache() { for (const k of Object.keys(spotCache)) delete spotCache[k]; }

export function commodityUsdToTL(usdPriceHam, info, usdTry) {
  if (!(usdPriceHam > 0)) return null;
  // Kaynağın para alt birimi (1.6.8): tahıllar Yahoo'da SENT (USX) cinsinden
  // gelir → `carpan: 0.01`. Tanımsızsa 1 (tüm diğer emtialar).
  const usdPrice = usdPriceHam * (info?.carpan ?? 1);
  if (info.symbol === 'GC=F' || info.symbol === 'SI=F' || info.symbol === 'PL=F' || info.symbol === 'PA=F') {
    const gramPrice = (usdPrice / 31.1035) * usdTry;
    if (ALTIN_GRAM[info.type] !== undefined) return Math.round(gramPrice * ALTIN_GRAM[info.type] * 100) / 100;
    if (info.type === 'gram' || info.type === 'has') return Math.round(gramPrice * 100) / 100;
    if (info.type === 'ons') return Math.round(usdPrice * usdTry * 100) / 100;
    if (info.type === 'kg' || info.type === 'kulce') return Math.round(gramPrice * 1000 * 100) / 100;
    return Math.round(gramPrice * 100) / 100;
  }
  return Math.round(usdPrice * usdTry * 100) / 100;
}

const ALTIN_GRAM = {
  'has':        1.000,   // Has altın = 1g saf (24 ayar)
  'ceyrek':     1.604,   // Çeyrek: 1.751g × 22/24
  'yarim':      3.218,   // Yarım:  3.510g × 22/24
  'tam':        6.435,   // Tam:    7.020g × 22/24
  // ⚠ 8 Eyl 2026 DÜZELTİLDİ (6.062 → 6.615). Eski değer ve yanındaki
  //   "Cumhuriyetten farklı ağırlık" yorumu İKİSİ DE yanlıştı: Ata Lira,
  //   Cumhuriyet altın sikkelerinin bir türüdür — aynı 7,216 g, aynı 22 ayar,
  //   fark yalnız üzerindeki portre. Piyasa da birlikte fiyatlıyor
  //   (8 Eyl: Cumhuriyet 45.161-45.842 · Ata 44.978-46.110).
  //   Eski çarpanla FÖY Atayı referans ortasından %8,68 DÜŞÜK gösteriyordu.
  'ata':        6.615,   // Ata Lira = Cumhuriyet: 7.216g × 22/24
  'cumhuriyet': 6.615,   // Cumhuriyet: 7.216g × 22/24
  'gremse':    16.078,   // Gremse: 17.540g × 22/24
  'ikibuçuk':  16.088,   // 2.5 Altın: 17.550g × 22/24
  'bes':       32.175,   // 5 Altın: 35.100g × 22/24
  'kg':         1000,    // Kg altın (24 ayar)
  'kulce':      1000,    // Külçe altın (24 ayar)
  // ⚠ 8 Eyl 2026 DÜZELTİLDİ (10.000 → 9.16667). Çarpan SAF altın gram
  //   fiyatıyla çarpılıyor, yani 10.000 ürünü 24 AYAR sayıyordu. Ürün 22 ayar:
  //   10 g bilezikte 9,1667 g saf altın var. Fazlalık tam 24/22 = %9,09.
  //   Piyasa doğrulaması: 22 ayar bilezik gramı 6.220,79 / saf gram 6.858,08
  //   = 0,907 ≈ 22/24. Eski çarpanla FÖY %10,34 YÜKSEK gösteriyordu.
  'ajda':       9.16667, // Bilezik 10 g × 22 ayar = 10 × 22/24 g saf
};



export async function fetchCommodityPrice(name) {
  // Tüm emtialar için Yahoo Finance — güncel fiyat ve açılış fiyatı aynı kaynaktan
  const info = COMMODITY_SYMBOLS[name];
  if (!info) return null;
  try {
    const [data, usdTry, k] = await Promise.all([
      fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${info.symbol}?interval=1d&range=1d&_=${Date.now()}`),
      fetchUsdTryGercek(),
      getSpotRatio(info.symbol),
    ]);
    const usdPrice = data?.chart?.result?.[0]?.meta?.regularMarketPrice;
    if (!usdPrice || !usdTry) return null; // kur yoksa yedekle fiyat uydurma
    // Değerli metalde k = spot/vadeli → usdPrice × k = spot fiyat.
    // Diğer emtiada k = 1 → hiçbir şey değişmez.
    return commodityUsdToTL(usdPrice * k, info, usdTry);
  } catch (e) { return null; }
}

// ── HİSSE SENEDİ ─────────────────────────────────────────────
// Piyasa takvimleri ve seans kararları services/marketPolicy.js'e taşındı —
// TEK OTORİTE orasıdır. Buradaki kopyalar (BIST_HOLIDAYS_2026 / US_HOLIDAYS_2026,
// getBISTMarketState / getUSMarketState) silindi; ikinci bir takvim kaynağı
// tutmak, iki dosyanın sessizce ayrışması demekti.
//
// prices.js artık SAF VERİ KATMANIDIR: fiyatı olduğu gibi getirir, native para
// biriminde döndürür. "Bu fiyat portföye yazılabilir mi?" kararını App.js
// marketPolicy kapılarıyla verir. Aşağıdaki 'pre'/'closed' koruması ikinci
// savunma hattı olarak korunur (Yahoo'nun bayat regularMarketPrice'ına karşı).

// Eski API uyumluluğu — App.js dışında çağıran kalmadıysa da dışa açık kalsın.
export function getBISTMarketState(nowMs = Date.now()) {
  const s = getAssetMarketStatus({ type: 'BIST' }, nowMs).session;
  if (s === SESSION.PRE_OPEN)    return 'pre';
  if (s === SESSION.LIVE)        return 'open';
  if (s === SESSION.UNKNOWN)     return 'open';   // takvim bilinmiyor → fiyatı dondurma
  if (s === SESSION.AFTER_CLOSE) return 'after';
  return 'closed';
}

export function getUSMarketState(nowMs = Date.now()) {
  const s = getAssetMarketStatus({ type: 'YHisse' }, nowMs).session;
  if (s === SESSION.PRE_OPEN)    return 'pre';
  if (s === SESSION.LIVE)        return 'open';
  if (s === SESSION.UNKNOWN)     return 'open';
  if (s === SESSION.AFTER_CLOSE) return 'after';
  return 'closed';
}


// ── Önceki seansın kapanışı — GÜNLÜK barlardan (1h yedekli) ───────────────
// Bu fonksiyon "bugünden önceki son geçerli bar"ı bulur; hangi INTERVAL ile
// çağrıldığı önemlidir:
//
// 24 Tem 2026 — GÜNLÜK BARA DÖNÜLDÜ. Referans SEANS KAPANIŞI olmalı.
//   1h ile çağrıldığında son bar BIST'te 17:30 damgalıydı (seans 18:00'de kapanır),
//   yani referans kapanış değildi → günlük değişim Yahoo'dan 0,5–1 puan sapıyordu.
//   Ölçüm: GARAN 1h %+0,24 / 1d %+0,48 · EREGL 1h %−2,25 / 1d %−1,76.
//   meta.regularMarketPrice 1d çağrısında da GÜNCEL geliyor → tek çağrı yeterli.
//
// ⚠️ 17 Tem 2026 vakası hâlâ geçerli, bu yüzden 1h YEDEKTE:
//   Yahoo, 15-16 Temmuz'un günlük barlarını TÜM BIST için NULL döndürmüştü
//   (16 Tem'de piyasa açıktı). Eski kod sessizce 14 Temmuz'a düşüp onu "dünkü kapanış"
//   sandı → DSTKF -%18,96 gösterdi, gerçek -%9,99'du (TUPRS +%6,28 ≠ gerçek +%0,52).
//   Artık: günlük bar boşsa saatliğe düşülür (kapanış kadar hassas değil ama boş kalmaz),
//   ayrıca dönen TARİH marketPolicy ile doğrulanır — tutmazsa referans kilitlenmez.
//
// meta.chartPreviousClose KULLANILMAZ: hem ADJUSTED (bedelsiz/temettü düzeltmeli)
// hem de hangi güne ait olduğu bilinmiyor (aynı vakada 13 Temmuz'u gösteriyordu).
// Tarihi bilinmeyen bir referans, doğrulanamayan bir referanstır.
//
// Dönen tarih, marketPolicy'nin `getPreviousSessionDate` beklentisiyle karşılaştırılır;
// tutmuyorsa applyPriceUpdate referansı kilitlemez.
//
// `sonGun` (11 Kas 2026, ABD önceki seans): verilirse o gün DAHİL en son bar
// alınır (bugünü dışlamak yerine). ABD hissesinde kapanış sonrası TR gecesinde
// son tamamlanan seans bugünün ET günüdür; o pencerede "bugünden önceki bar"
// dünü verir. Ayrıca bir önceki geçerli bar da döner (`oncekiClose/oncekiDate`)
// — önceki seansın değişimi için; tarihini politika takvimden doğrular.
function findPrevSessionClose(result, isUS, nowMs = Date.now(), sonGun = null) {
  const bos = { close: null, date: null, oncekiClose: null, oncekiDate: null };
  const ts = result?.timestamp;
  const cl = result?.indicators?.quote?.[0]?.close;
  if (!ts || !cl || ts.length === 0) return bos;
  const parts = (ms) => (isUS ? getETParts(ms) : getTRParts(ms));
  const todayStr = parts(nowMs).dateStr;
  const bulunan = [];
  for (let i = ts.length - 1; i >= 0 && bulunan.length < 2; i--) {
    const ms = ts[i] * 1000;
    const barDate = parts(ms).dateStr;
    if (sonGun ? barDate > sonGun : barDate >= todayStr) continue; // sınırdan yeni → atla
    if (cl[i] == null || !(cl[i] > 0)) continue;    // boş bar → atla
    if (bulunan.length && bulunan[0].date === barDate) continue;   // aynı güne ikinci bar
    bulunan.push({ close: Math.round(cl[i] * 10000) / 10000, date: barDate });
  }
  if (!bulunan.length) return bos;
  return { close: bulunan[0].close, date: bulunan[0].date,
           oncekiClose: bulunan[1]?.close ?? null, oncekiDate: bulunan[1]?.date ?? null };
}

// ── BOŞ SON BAR (17 Kas 2026, gerçek Yahoo cevabı, Salı 09:20 TSİ) ─────────────
// Yahoo, biten seansın günlük barını saatlerce `close: null` bırakıyor; o günün kapanışı
// yalnız `meta.regularMarketPrice`'ta (ve `regularMarketTime` o günün seans SONRASINI
// gösteriyor: THYAO 16 Kas 18:09:55 TSİ = 323,5). findPrevSessionClose boş barı atlayıp
// bir önceki günü (Cuma) "son kapanış" sanıyordu; takvim Pazartesi beklediği için
// politika reddediyordu → BIST'te son seans değişimi YOK, cari fiyat da bir gün eski.
// Kapalı piyasada: meta'nın zamanı, bulunan son bardan YENİ, bugünden ESKİ bir güne ve o
// günün seans kapanışından sonrasına aitse, o günün kapanışı meta fiyatıdır; bulunan bar
// bir önceki kapanış olur. Tarihi yine politika takvimden doğrular.
function metaKapanisiyla(result, isUS, f, nowMs, sonGun = null) {
  const meta = result?.meta;
  const fiyat = Number(meta?.regularMarketPrice);
  const t = Number(meta?.regularMarketTime);
  if (!(fiyat > 0) || !(t > 0)) return f;
  const parts = isUS ? getETParts(t * 1000) : getTRParts(t * 1000);
  const bugun = (isUS ? getETParts(nowMs) : getTRParts(nowMs)).dateStr;
  const gun = parts.dateStr;
  if (sonGun ? gun > sonGun : gun >= bugun) return f;           // bugünün (bitmemiş) fiyatı değil
  if (f.date && gun <= f.date) return f;                         // bar zaten o günü (ya da yenisini) veriyor
  const kapanisDk = isUS ? 16 * 60 : 18 * 60;                    // seans sonu (ET 16:00 · TSİ 18:00)
  if (parts.min < kapanisDk) return f;                           // gün içi son fiyat kapanış değildir
  return { close: Math.round(fiyat * 10000) / 10000, date: gun, oncekiClose: f.close, oncekiDate: f.date };
}

// Seans içi yedek: range=1d penceresinin günü bugünse meta.chartPreviousClose (önceki işlem
// gününün kapanışı) | null. Gün tutmazsa ya da değer yoksa null — uydurma yok.
export async function bistMetaOncekiKapanis(yahooSymbol, nowMs = Date.now()) {
  try {
    const d = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${yahooSymbol}?interval=1d&range=1d&_=${Date.now()}`,
      { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } });
    const r = d?.chart?.result?.[0];
    const cp = r?.meta?.chartPreviousClose;
    const basSn = r?.timestamp?.[0] ?? r?.meta?.currentTradingPeriod?.regular?.start;
    if (!(cp > 0) || !(basSn > 0)) return null;
    if (getTRParts(basSn * 1000).dateStr !== getTRParts(nowMs).dateStr) return null;
    return Math.round(cp * 10000) / 10000;
  } catch (e) { return null; }
}

export async function fetchStockPrice(symbol, type) {
  // Yahoo'da olmayan BIST kağıdı (Darphane altın sertifikası): iki bağımsız kaynak,
  // önceki kapanış uzlaşmalı. Ayrıntı: services/kapanisUzlasi.js (8 Eki 2026).
  if (type === 'BIST' && YAHOO_DISI_BIST.has(String(symbol || '').toUpperCase())) {
    try { return await yahooDisiBistFiyati(String(symbol).toUpperCase()); } catch (e) { return null; }
  }
  try {
    const yahooSymbol = type === 'BIST' ? bistYahooSembol(symbol) : symbol.toUpperCase();

    // BIST: tek API çağrısından hem güncel fiyat hem önceki seansın kapanışı.
    // interval=1d — referans RESMİ KAPANIŞ olmalı (24 Tem). 1h yedekte duruyor.
    if (type === 'BIST') {
      const marketState = getBISTMarketState();
      // GÜNLÜK bar (1d): referans = RESMİ SEANS KAPANIŞI.
      // 24 Tem: 1h kullanılıyordu ve son saatlik bar 17:30 damgalıydı — BIST 18:00'de
      // kapanıyor, yani referans kapanış DEĞİLDİ. Yüzde Yahoo'dan 0,5–1 puan sapıyordu.
      // meta.regularMarketPrice 1d çağrısında da GÜNCEL geliyor (ölçüldü) → tek çağrı yeter.
      const data   = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${yahooSymbol}?interval=1d&range=10d&_=${Date.now()}`, { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } });
      const result = data?.chart?.result?.[0];
      if (!result) return null;
      const meta   = result.meta;

      // 17 Kas 2026 (TestFlight 156, Salı sabah seans öncesi): kapalı piyasada son seansın
      // değişimi için BİR ÖNCEKİ seansın kapanışı da gerekir (ABD dalı zaten döndürüyordu;
      // BIST'te yoktu → uygulama son seansı canlı görmediyse BIST satırı boş kalıyordu).
      let { close: prev, date: prevDate, oncekiClose, oncekiDate } =
        (marketState === 'pre' || marketState === 'closed')
          ? metaKapanisiyla(result, false, findPrevSessionClose(result, false), Date.now())
          : findPrevSessionClose(result, false);
      // YEDEK: günlük barlar tatil sonrası NULL dönebiliyor (17 Tem DSTKF vakası).
      // O durumda saatlik bara düş — kapanış kadar hassas değil ama boş kalmaktan iyi.
      if (!prev) {
        const alt = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${yahooSymbol}?interval=1h&range=5d&_=${Date.now()}`, { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } });
        const altR = alt?.chart?.result?.[0];
        if (altR) { const f = findPrevSessionClose(altR, false); prev = f.close; prevDate = f.date; }
        oncekiClose = null; oncekiDate = null; // saatlik barda önceki seans güvenilir değil
      }

      // ── BOŞ ÖNCEKİ GÜN BARI, SEANS İÇİ (3 Ara 2026 ölçümü, veri lisansı faz 1) ──────────
      // Yahoo 2 Ara günlük barının kapanışını 3 Ara seans içinde de 48/48 hissede `null` verdi
      // (17 Tem / 8 Eki deseni). 8 Eki–2 Ara arası İş Yatırım + TradingView uzlaşması bunu
      // kapatıyordu; faz 1'de tek kaynak Yahoo. Aynı Yahoo'nun range=1d cevabındaki
      // `meta.chartPreviousClose` resmî kapanışla 48/48 birebir tuttu (Actions, 07:00Z).
      // Yedek YALNIZ tarih tutunca: range=1d penceresinin günü BUGÜN (TSİ) olmalı — o zaman
      // chartPreviousClose bir önceki işlem gününün kapanışıdır ve takvimin beklediği gün
      // olarak etiketlenir. Tutmazsa önceki kapanış boş kalır → politika kilitlemez, değişim
      // gizli kalır (yanlış değer 0 kuralı; Tuna 3 Ara).
      if ((marketState === 'open' || marketState === 'after') && prevDate !== getPreviousSessionDate({ type: 'BIST' })) {
        const yedek = await bistMetaOncekiKapanis(yahooSymbol);
        if (yedek) { prev = yedek; prevDate = getPreviousSessionDate({ type: 'BIST' }); }
      }

      // 'pre' VEYA 'closed' (hafta sonu/resmi tatil): piyasa hiç işlem görmedi/görmüyor —
      // Yahoo'nun regularMarketPrice'ına güvenme, en son bilinen kapanışı sabit göster.
      if (marketState === 'pre' || marketState === 'closed') {
        if (!prev) return null;
        // AZ BARLI KAĞIT (18 Kas 2026, GLDTR): Yahoo'da bir önceki kapanış yoksa eskiden
        // TradingView'e ek istek atılıyordu. Veri lisansı faz 1 (3 Ara 2026, Orçun: "TradingView
        // ve iş yatırım bağlantılarını çıkaralım"): TradingView çıktı — önceki seans değişimi o
        // kâğıtta boş kalır (8 Eki öncesi davranış; yanlış değil, eksik).
        // Tarihi politika doğrular (oncekiIslemGunu); tutmazsa yazılmaz.
        return { priceTRY: prev, priceOriginal: prev, currency: 'TRY',
                 previousClose: prev, previousCloseOriginal: prev,
                 previousCloseSessionDate: prevDate,
                 oncekiKapanisOriginal: oncekiClose ?? null, oncekiKapanisSessionDate: oncekiDate ?? null,
                 fxRate: 1 };
      }
      const price = meta?.regularMarketPrice;
      if (!price) return null;
      // prev null olabilir → applyPriceUpdate kendi kaydımıza (unitPriceNative) düşer.
      return { priceTRY: price, priceOriginal: price, currency: 'TRY',
               previousClose: prev, previousCloseOriginal: prev,
               previousCloseSessionDate: prevDate, fxRate: 1 };
    }

    // YHisse/ETF: tek çağrıda hem güncel fiyat hem önceki seansın kapanışı.
    // priceOriginal / previousCloseOriginal NATIVE USD'dir — günlük değişim bunlardan
    // hesaplanır, böylece kur hareketi yüzdeye bulaşmaz. priceTRY yalnızca portföyün
    // TL değeri içindir (canlı kurla oynaması onaylı).
    const marketState = getUSMarketState();
    // GÜNLÜK bar (1d) — BIST ile aynı gerekçe: referans RESMİ KAPANIŞ olmalı,
    // son saatlik bar seans sonu değil. (24 Tem düzeltmesi)
    const data   = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${yahooSymbol}?interval=1d&range=10d&_=${Date.now()}`, { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } });
    const result = data?.chart?.result?.[0];
    if (!result) return null;
    let price      = result.meta?.regularMarketPrice;
    const currency = result.meta?.currency;

    // ET ekseninde önceki seansın kapanışı + tarihi.
    // Piyasa kapalıyken sınır SON TAMAMLANAN seanstır (kapanış sonrası TR
    // gecesinde bugünün ET günü) — politika aynı günü bekler (sonTamamlananSeans).
    const kapali = marketState === 'pre' || marketState === 'closed';
    const sonGun = kapali ? sonTamamlananSeans({ type: 'YHisse' }) : null;
    let { close: prev, date: prevDate, oncekiClose, oncekiDate } = kapali
      ? metaKapanisiyla(result, true, findPrevSessionClose(result, true, Date.now(), sonGun), Date.now(), sonGun)
      : findPrevSessionClose(result, true, Date.now(), sonGun);
    // YEDEK: günlük bar boşsa saatliğe düş (tatil sonrası NULL vakası).
    // Saatlik barda "önceki seans" kapanışı güvenilir değil → o yoldan gelmez.
    if (!prev) {
      const alt = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${yahooSymbol}?interval=1h&range=5d&_=${Date.now()}`, { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } });
      const altR = alt?.chart?.result?.[0];
      if (altR) { const f = findPrevSessionClose(altR, true, Date.now(), sonGun); prev = f.close; prevDate = f.date; }
      oncekiClose = null; oncekiDate = null;
    }

    // 'pre' VEYA 'closed': seans hiç açılmadı/kapandı — son onaylı kapanışı göster.
    if (marketState === 'pre' || marketState === 'closed') {
      if (!prev) return null;
      price = prev;
    }
    if (!price) return null;

    if (currency === 'USD') {
      const usdTry = await fetchUsdTryGercek();
      if (!usdTry) return null; // yedek kurla fiyat uydurma (%21 düşük TL fiyat)
      return {
        priceTRY:                 price * usdTry,
        priceOriginal:            price,
        currency:                 'USD',
        previousClose:            prev != null ? prev * usdTry : null,
        previousCloseOriginal:    prev,
        previousCloseSessionDate: prevDate,
        oncekiKapanisOriginal:    kapali ? oncekiClose : null,
        oncekiKapanisSessionDate: kapali ? oncekiDate : null,
        fxRate:                   usdTry,
      };
    }
    return {
      priceTRY:                 price,
      priceOriginal:            price,
      currency:                 currency || 'TRY',
      previousClose:            prev,
      previousCloseOriginal:    prev,
      previousCloseSessionDate: prevDate,
      oncekiKapanisOriginal:    kapali ? oncekiClose : null,
      oncekiKapanisSessionDate: kapali ? oncekiDate : null,
      fxRate:                   1,
    };
  } catch (e) {
    return null;
  }
}

// ─────────────────────────────────────────────────────────────
// ARAMA + TEFAS — 17 Tem 2026'da fetchStockPrice düzenlenirken yanlış blok
// sınırı yüzünden kazara silinmişti (Sentry: "searchYahooSymbols is not a
// function"). Aynen geri yüklendi; fiyat motoru değişikliklerinden etkilenmez.
// ─────────────────────────────────────────────────────────────
export async function searchYahooSymbols(query, type) {
  try {
    const url    = `https://query1.finance.yahoo.com/v1/finance/search?q=${encodeURIComponent(query)}&quotesCount=8&newsCount=0`;
    const data   = await fetchJson(url);
    const quotes = data?.quotes || [];
    return quotes
      .filter(q => {
        if (!q.symbol || (!q.shortname && !q.longname)) return false;
        if (type === 'BIST')   return q.symbol.endsWith('.IS');
        if (type === 'YHisse') return ['NMS','NYQ','NGM','ASE','PCX','BTS'].includes(q.exchange);
        return true;
      })
      .map(q => ({
        symbol:   type === 'BIST' ? q.symbol.replace('.IS', '') : q.symbol,
        name:     q.shortname || q.longname || q.symbol,
        exchange: q.exchange,
      }));
  } catch (e) { return []; }
}

// ── TEFAS FON FİYATI ─────────────────────────────────────────
export async function fetchTefasPrice(fundCode) {
  // finans.dokuz.gen.tr (eski Yöntem 1) KALDIRILDI — 12 Eki 2026, Orçun: adres
  // çözülmüyordu (GitHub sunucusundan "Name or service not known", yatırım fonu
  // dahil; foy-fon-updater- run 38240255283). Fon fiyatının asıl yolu zaten
  // Gist'ti: güncelleyici TEFAS'tan her iş günü yazıyor, uygulama oradan okuyor
  // (App.js fetchTazeFonFiyati · fiyat döngüsü). Bu fonksiyon null dönerse
  // çağıran Gist'e geçer; davranış değişmez, yalnız ölü istek gider.

  // Yahoo Finance üzerinden fon (bazı fonlar var; 12 Eki ölçümünde AAK/AEK/AEH 404)
  try {
    const yahooCode = fundCode + '.IS';
    const data = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${yahooCode}?interval=1d&range=5d&_=${Date.now()}`);
    const price = data?.chart?.result?.[0]?.meta?.regularMarketPrice;
    if (price) return price;
  } catch (e) {}

  return null;
}

// ── TEFAS FON ARAMA — fon kodu ile direkt fiyat ─────────────
export async function searchTefasFunds(query) {
  try {
    // Kullanıcı fon kodu giriyor (AAK, TKF gibi)
    // Direkt fiyat çekmeyi dene
    const code  = query.toUpperCase().trim();
    const price = await fetchTefasPrice(code);
    if (price) {
      return [{ symbol: code, name: code + ' — TEFAS Fonu', price }];
    }
    return [];
  } catch (e) { return []; }
}

// ── GÜNLÜK BAZ FİYATLARI (dünün kapanışı) ───────────────────
// BIST/YHisse/Emtia/Döviz için previousClose — piyasa kapalıyken bile güvenilir
async function fetchYahooPrevClose(yahooSymbol) {
  try {
    const data = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${yahooSymbol}?interval=1d&range=5d&_=${Date.now()}`, { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } });
    const prev = data?.chart?.result?.[0]?.meta?.chartPreviousClose
              || data?.chart?.result?.[0]?.meta?.previousClose;
    return prev || null;
  } catch (e) { return null; }
}

export async function fetchStockOpenPrice(symbol, type) {
  try {
    const yahooSymbol = type === 'BIST' ? bistYahooSembol(symbol) : symbol.toUpperCase();

    if (type === 'BIST') {
      // BIST: dünün gerçek kapanışı — bar datasından okuyoruz
      // chartPreviousClose adjusted fiyat dönebiliyor (temettü/bedelsiz sonrası), bu yapay fark yaratır.
      // Bunun yerine timeseries'in son tamamlanmış gün bar'ının close'unu alıyoruz.
      const data   = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${yahooSymbol}?interval=1d&range=5d&_=${Date.now()}`, { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } });
      const result = data?.chart?.result?.[0];
      if (!result) return null;

      const timestamps = result.timestamp;
      const closes     = result.indicators?.quote?.[0]?.close;
      if (!timestamps || !closes || timestamps.length === 0) {
        // Fallback: meta alanları
        return result.meta?.chartPreviousClose || result.meta?.previousClose || null;
      }

      // Bugünün başlangıcı (TR saati ile UTC'ye çevrilmiş)
      const todayStartMs = trMidnightMs(); // TR gün başı (UTC günü DEĞİL)

      // Bugünden önceki son geçerli close → dünün kapanışı
      let prevClose = null;
      for (let i = timestamps.length - 1; i >= 0; i--) {
        if (timestamps[i] * 1000 < todayStartMs && closes[i] != null && closes[i] > 0) {
          prevClose = closes[i];
          break;
        }
      }

      return prevClose || result.meta?.chartPreviousClose || null;
    }

    // YHisse/ETF: önceki günün resmi kapanış fiyatı (chartPreviousClose)
    // After-hours fiyatını baz almak kazanç açıklaması gibi olayları gün içi değişime karıştırır.
    const data = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${yahooSymbol}?interval=1d&range=5d&_=${Date.now()}`, { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } });
    const result = data?.chart?.result?.[0];
    if (!result) return null;

    const timestamps = result.timestamp;
    const closes     = result.indicators?.quote?.[0]?.close;

    if (timestamps && closes && timestamps.length > 0) {
      const todayStartMs = trMidnightMs(); // TR gün başı

      // Bugünden önceki son geçerli kapanış → dünün resmi kapanışı
      for (let i = timestamps.length - 1; i >= 0; i--) {
        if (timestamps[i] * 1000 < todayStartMs && closes[i] != null && closes[i] > 0) {
          const prevClose = closes[i];
          const currency  = result.meta?.currency;
          if (currency === 'USD') {
            const usdTry = await fetchUsdTry();
            return prevClose * usdTry;
          }
          return prevClose;
        }
      }
    }

    // Fallback: meta alanı
    const prev = result.meta?.chartPreviousClose || result.meta?.previousClose;
    if (!prev) return null;
    const currency = result.meta?.currency;
    if (currency === 'USD') {
      const usdTry = await fetchUsdTry();
      return prev * usdTry;
    }
    return prev;
  } catch (e) { return null; }
}

export async function fetchCommodityOpenPrice(name) {
  // Tüm emtialar için Yahoo Finance'tan gece yarısı fiyatını al
  const info = COMMODITY_SYMBOLS[name];
  if (!info) return null;
  
  try {
    const [data, usdTry, k] = await Promise.all([
      fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${info.symbol}?interval=5m&range=2d&_=${Date.now()}`),
      // GECE YARISI kuru (8 Eki 2026): referans 00:00'ın fiyatıdır, kuru da 00:00'ın
      // olmalı. Eskiden kilit anının kuru kullanılıyordu → gece boyunca kurdaki
      // hareket gram altının günlük değişiminden düşüyordu.
      fetchGeceYarisiUsdTry(),
      getSpotRatio(info.symbol),
    ]);
    const result = data?.chart?.result?.[0];
    const timestamps = result?.timestamp;
    const closes     = result?.indicators?.quote?.[0]?.close;
    if (!timestamps || !closes) return null;

    // Bugün gece yarısı TR saati — cihaz TZ'sinden bağımsız. ±10 dk ortanca.
    const midnightMs = trMidnightMs();
    const vadeliGece = geceYarisiDegeri(timestamps, closes, midnightMs);
    if (!(vadeliGece > 0)) return null;

    // SPOT BAZI: cari fiyatla AYNI oran. İkisi aynı k ile ölçeklendiği için
    // günlük değişim yüzdesi değişmez (bkz. SPOT_SYMBOLS açıklaması).
    // Değerli metal değilse k = 1 → satır etkisiz.
    const usdMidnight = vadeliGece * k;

    // Çevrim TEK fonksiyondan (1.6.8). Burada aynı dalların bir KOPYASI vardı;
    // sent çarpanı (buğday/mısır) yalnız commodityUsdToTL'e eklenseydi gün
    // açılış referansı 100 kat yüksek kalırdı. Metallerde dallar birebir aynı.
    return commodityUsdToTL(usdMidnight, info, usdTry);
  } catch (e) { return null; }
}

export async function fetchCurrencyOpenPrice(symbol) {
  const yahooSym = CURRENCY_SYMBOLS[symbol.toUpperCase()];
  if (!yahooSym) return null;
  try {
    // 00:00 TR saatindeki fiyat — emtia ve kripto ile aynı mantık
    const data = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/${yahooSym}?interval=5m&range=2d&_=${Date.now()}`);
    const result = data?.chart?.result?.[0];
    const timestamps = result?.timestamp;
    const closes     = result?.indicators?.quote?.[0]?.close;
    if (!timestamps || !closes) {
      // Fallback: hafta sonu veya piyasa kapalıysa previousClose
      const prev = result?.meta?.chartPreviousClose || result?.meta?.previousClose;
      return prev || null;
    }
    const midnightMs = trMidnightMs();
    // ±10 dk ortanca (8 Eki 2026): TL çaprazları gece yarısı ince işlem görüyor;
    // tek bar 5 dakikada %0,15 sıçrayabiliyor.
    const gece = geceYarisiDegeri(timestamps, closes, midnightMs);
    if (!(gece > 0)) {
      const prev = result?.meta?.chartPreviousClose || result?.meta?.previousClose;
      return prev || null;
    }
    return gece;
  } catch (e) { return null; }
}

export async function fetchCryptoOpenPrice(symbol) {
  try {
    const up = symbol.toUpperCase();
    const binanceSym = BINANCE_SYMBOLS[up];
    if (!binanceSym) return null;
    // Kur da gece yarısının (8 Eki 2026): referans TL'de 00:00'ın fiyatıdır.
    // Eskiden kilit anının kuru kullanılıyordu → gece boyunca kurdaki hareket
    // kriptonun TL günlük değişiminden düşüyordu. Orçun: "kriptoda gece 00:00 kalsın".
    const usdTry = await fetchGeceYarisiUsdTry();
    // TR gece yarısı = kriptonun günlük referans miladı (7/24 piyasa, seans yok).
    const startMs = trMidnightMs();
    const data = await fetchBinance(
      `/api/v3/klines?symbol=${binanceSym}&interval=1h&startTime=${startMs}&limit=1`,
      `klines ${up}`
    );
    if (!Array.isArray(data) || data.length === 0) {
      devLog(`${up}: klines boş → günlük referans kilitlenemiyor`);
      return null;
    }
    const openUSD = parseFloat(data[0]?.[1]); // kline open fiyatı
    if (!(openUSD > 0) || !isFinite(openUSD)) {
      devLog(`${up}: klines open geçersiz →`, data[0]?.[1]);
      return null;
    }
    return openUSD * usdTry;
  } catch (e) {
    devLog('fetchCryptoOpenPrice beklenmedik hata:', e?.message);
    return null;
  }
}


// ═══════════════════════════════════════════════════════════════════════════
// AY BAŞI FİYATI — salt performans motorunun (portföy geliri + grafik) temeli
//
// KURAL (Kapsam v2 §3): "Ay başı referansı = ayın 1'i 00:00 TR anında, o varlığın
// EN SON gerçekleşmiş kapanış/işlem fiyatı." Yani 1'inden GERİYE bakılır.
// Örn: 27 Haziran son işlem, 28 Haz–3 Tem bayram → Temmuz referansı = 27 Haz kapanışı.
//
// Kripto istisnası: 7/24, kapanış kavramı yok → referans = 1'i 00:00 TR barı (o anki fiyat).
//
// Tüm türlerde tarih doğrulaması: dönen barın gerçek tarihi mantıklı aralıkta mı?
// (17 Tem dersi — Yahoo sessizce eski/yanlış bar döndürebilir.)
//
// Dönüş: { priceTL, priceNative, refCurrency, barDate, source } | null
//   priceTL     : TL birim fiyat (portföy geliri hep TL toplar)
//   priceNative : YHisse için USD, diğerleri için = priceTL
//   refCurrency : 'USD' (YHisse) | 'TRY'
//   barDate     : referans barın gerçek tarihi (doğrulama/log için)
// ═══════════════════════════════════════════════════════════════════════════

// Bir ayın "1'i 00:00 TR"sinin gerçek UTC ms'si
function monthStartMs(year, month0) {
  return Date.UTC(year, month0, 1, 0, 0, 0) - 3 * 3600000; // TR 00:00 = UTC 21:00 önceki gün
}

// Yahoo chart'tan: hedef ms'den ÖNCEKİ (o an dahil değil) son geçerli günlük kapanış.
// axisTR: BIST/emtia/döviz TR ekseni; YHisse ET ekseni (sadece tarih etiketleme için).
function pickLastCloseBefore(result, targetMs) {
  const ts = result?.timestamp;
  const cl = result?.indicators?.quote?.[0]?.close;
  if (!ts || !cl || ts.length === 0) return null;
  let best = null;
  for (let i = 0; i < ts.length; i++) {
    const ms = ts[i] * 1000;
    if (ms >= targetMs) break;               // 1'i 00:00 TR'ye ULAŞTIK → dur
    if (cl[i] == null || !(cl[i] > 0)) continue;
    best = { ms, close: cl[i] };             // en son geçerli "önceki" bar
  }
  return best;
}

// ── AY BAŞI KURU (30 Kas 2026) ─────────────────────────────────────────────
// USD fiyatlı bir varlığın (YHisse, Emtia, Kripto) ay başı TL referansı, ay başı
// USD fiyatı × AYNI ANIN kuru olmalıdır. Emtia ve Kripto eskiden BUGÜNÜN kurunu
// kullanıyordu: TL değer kaybettikçe ay başı değeri şişiyor, "Bu Ay" portföy
// gelirinde kur kazancı kayboluyordu (Kasım: 49,94 → 50,78, altında ~%1,7 düşük
// gelir; AJANDA 30 Kas, ders D-0031). YHisse yolu zaten doğruydu; üç yol artık
// aynı seçimi kullanır.
// Saf seçim: USDTRY günlük serisinde hedef andan ÖNCEKİ son kapanış; bar yoksa
// canlı kur (yaklaşık — eski davranış, uydurma değil).
export function ayBasiKurSec(fxResult, targetMs, canliKur) {
  const fxBar = fxResult ? pickLastCloseBefore(fxResult, targetMs) : null;
  return fxBar ? { fx: fxBar.close, kaynak: 'ay-basi', barMs: fxBar.ms }
               : { fx: canliKur, kaynak: 'canli', barMs: null };
}

// Ağ kısmı: YHisse yolundaki isteğin birebir aynısı (Yahoo `_=` KORUNUR).
async function fetchAyBasiKuru(targetMs) {
  const fxData = await fetchJson(`https://query1.finance.yahoo.com/v8/finance/chart/USDTRY=X?interval=1d&range=2mo&_=${Date.now()}`, { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } });
  const secim = ayBasiKurSec(fxData?.chart?.result?.[0] || null, targetMs, null);
  if (secim.fx > 0) return secim;
  return { fx: await fetchUsdTry(), kaynak: 'canli', barMs: null }; // kur barı yoksa canlı kur (yaklaşık)
}

// ── SERİ KURU (30 Kas 2026) ────────────────────────────────────────────────
// `fetchPriceSeries` USD fiyatlı her noktayı (Emtia, ABD hissesi, Kripto) eskiden BUGÜNÜN
// kuruyla çeviriyordu ("ay boyu tek kur"). Sonuç: kapanan ayın arşivlenen portföy geliri
// (App.js kapananAyPortfoyGeliri) altında ve ABD hissesinde kur kazancını hiç görmüyordu;
// ay başı (fetchMonthOpenPrice, ay başı kuru) ile seri ayrı kurla çalışıyordu.
// Kural: bir nokta, o fiyatın "son fiyat" olarak geçerli olduğu aralığın sonundaki USDTRY
// günlük kapanışıyla çevrilir. Aralık sonu (uc) = min(sonraki noktanın TR gün başı,
// noktanın ayını izleyen ayın 1'i 00:00 TR, nowMs). Ay sınırı kesmesi sayesinde ayın son
// noktası fetchMonthOpenPrice'ın seçtiği barın TA KENDİSİYLE çevrilir (aynı
// pickLastCloseBefore kuralı). Yahoo USDTRY Cuma yerine Cumartesi barı yayınladığında
// (marketPolicy notu) Cuma noktası Cumartesi barını alır, Perşembe'ye kaymaz.
// Bugünün noktası (gerçek bugün) CANLI kurla: kart ve cari fiyatla basamak olmaz.
// Kur barı yoksa canlı kur (eski davranış, uydurma değil).
// Saf: gunler artan sıralı TR gün anahtarları. Dönüş { gün: { fx, kaynak } }.
export function seriKurSec(gunler, fxResult, nowMs, canliKur, bugunKey = null) {
  const out = {};
  const ts = fxResult?.timestamp || [];
  const cl = fxResult?.indicators?.quote?.[0]?.close || [];
  const gunBas = (k) => Date.UTC(+k.slice(0, 4), +k.slice(5, 7) - 1, +k.slice(8, 10), 0, 0) - 3 * 3600000;
  let j = 0, son = null; // uc azalmaz (min of artanlar) → kur serisinde tek geçiş
  for (let i = 0; i < gunler.length; i++) {
    const g = gunler[i];
    if (bugunKey && g === bugunKey) { out[g] = { fx: canliKur, kaynak: 'canli' }; continue; }
    const sonraki = i + 1 < gunler.length ? gunBas(gunler[i + 1]) : Infinity;
    const ayUcu = monthStartMs(+g.slice(0, 4), +g.slice(5, 7)); // izleyen ayın 1'i 00:00 TR
    const uc = Math.min(sonraki, ayUcu, nowMs);
    while (j < ts.length && ts[j] * 1000 < uc) {
      if (cl[j] != null && cl[j] > 0) son = cl[j];
      j++;
    }
    out[g] = son != null ? { fx: son, kaynak: 'seri' } : { fx: canliKur, kaynak: 'canli' };
  }
  return out;
}

async function fetchKurSerisi(p1, p2) {
  const d = await fetchJson(
    `https://query1.finance.yahoo.com/v8/finance/chart/USDTRY=X?interval=1d&period1=${p1}&period2=${p2}`,
    { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } }
  );
  return d?.chart?.result?.[0] || null;
}

function trDateStr(ms) {
  const d = new Date(ms + 3 * 3600000);
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}-${String(d.getUTCDate()).padStart(2, '0')}`;
}

// ── FON / ALTIN SERTİFİKASI GEÇMİŞİ — TEK OKUMA NOKTASI ─────────────────────
// Hem `fetchPriceSeries` (grafik + ay kapanışı) hem `fetchMonthOpenPrice` (cari ay
// referansı) hem `fetchFonPrevClose` BU fonksiyondan okur. Ayrı okuma yolları olsaydı
// biri geçmişi görüp diğeri görmeyebilirdi — 1 Eyl 2026'da tam olarak bu oldu.
//
// Veri lisansı faz 1 (3 Ara 2026): kaynak artık bizim açık arşivimiz
// (foy-fon-updater-/gecmis) DEĞİL; telefon kendi isteğiyle alır:
//   · Fon     → TEFAS fonFiyatBilgiGetir (services/tefasDogrudan.js, günde bir kez, önbellekli)
//   · ALTINS1 → İş Yatırım (services/kapanisUzlasi.js altinSertifikasiGecmisi)
// Eski arşivin başladığı günden öncesi kırpılır (gecmisKirp) — grafik bugünküyle aynı
// başlar (Orçun 2 Ara: kullanıcı fark görmez).
//
// baslangicMs: çağıranın ihtiyaç duyduğu en eski an (periyot seçimi için).
// Dönüş: { 'YYYY-MM-DD': fiyat } | null
async function fetchFonArsivi(name, baslangicMs = null, nowMs = Date.now(), gerekenGun = null) {
  // `asset.name` sade fon kodudur (App.js'te TEFAS_FONLAR[0] ile eşleşiyor).
  const kod = String(name || '').trim().toUpperCase();
  if (YAHOO_DISI_BIST.has(kod)) return gecmisKirp(kod, await altinSertifikasiGecmisi(kod, { baslangicMs, nowMs }));
  if (!/^[A-Z0-9]{3}$/.test(kod)) return null;
  // Aralığa göre kırpılmıyor: pencere öncesi günler motorun fiyat tohumlamasına yarıyor.
  return gecmisKirp(kod, await fonGecmisi(kod, { baslangicMs, nowMs, gerekenGun }));
}

// ── FON: BELİRLİ BİR SEANSIN NAV'I ────────────────────────────────────────
// Günlük değişim referansı için: "bu fonun ŞU GÜNE ait NAV'ı neydi?"
//
// Diğer tiplerde bu bilgi sağlayıcıdan tarihiyle birlikte geliyor
// (`previousCloseSessionDate`) ve politika onu takvimden beklediği günle
// karşılaştırıyor. Fon'da böyle bir kaynak yoktu; App.js referans olarak
// "en son bildiğimiz NAV"ı geçiyor ve TARİH GEÇİRMİYORDU. Tarih null olunca
// politikadaki doğrulama kapısı atlanıyor ve kaç günlük olduğuna bakılmadan
// o değer "dünkü kapanış" sayılıyordu.
//
// Ölçüldü (4 Eyl 2026): uygulamayı 3 gün açmayan kullanıcı, fonda üç günlük
// hareketi tek günlük değişim olarak görüyordu (+%15 yerine +%4,55). Gerçek
// fonlarda sapma 0,33–2,39 puan; TGE'de işaret bile değişiyordu.
//
// Kendi arşivimiz 31 Tem 2026'dan beri seans başına bir NAV tutuyor; bu
// fonksiyon TAM TARİH eşleşmesi arar — en yakın güne DÜŞMEZ. Bulamazsa null
// döner ve politika kendi ikinci kaynağına (önceki seansta bizim kaydımız)
// düşer; o da yoksa değişim gizlenir. Yanlış göstermektense gizle.
export async function fetchFonPrevClose(name, sessionDate) {
  if (!sessionDate || !/^\d{4}-\d{2}-\d{2}$/.test(sessionDate)) return null;
  const gunMs = Date.UTC(+sessionDate.slice(0, 4), +sessionDate.slice(5, 7) - 1, +sessionDate.slice(8, 10)) - 3 * 3600000;
  const arsiv = await fetchFonArsivi(name, gunMs - 7 * 86400000, Date.now(), sessionDate);
  const v = arsiv?.[sessionDate];
  return typeof v === 'number' && v > 0 ? v : null;
}

// ── EMTİA / DÖVİZ: SON DOĞRULANMIŞ KAPANIŞ (TARİHİYLE) ────────────────────
// Piyasa kapalıyken cari fiyatın "uygulamanın son açıldığı an"da donmaması için.
// BIST/YHisse'de bu bilgi `fetchStockPrice` içinde zaten tarihiyle geliyor,
// Fon'da `fetchFonPrevClose` veriyor; Emtia ve Döviz'in böyle bir ucu yoktu.
//
// YENİ SAĞLAYICI EKLENMEDİ: aynı Yahoo günlük serisi (`fetchPriceSeries`)
// okunuyor, yalnız BUGÜNDEN ÖNCEKİ son bar seçiliyor. Bugünün barı bilinçli
// olarak dışarıda: kapalı günde zaten yoktur, açılış öncesinde ise tamamlanmış
// bir kapanış değildir.
//
// YALNIZ Emtia/Döviz içindir — ikisinde de native para birimi TL'dir ve seri
// TL döner. YHisse'de seri TL döndüğü hâlde native USD olduğu için bu fonksiyon
// ona UYGULANMAZ (orada `fetchStockPrice.previousCloseOriginal` kullanılır).
export async function fetchSonKapanis(asset, nowMs = Date.now()) {
  const type = asset?.type;
  if (type !== 'Emtia' && type !== 'Doviz') return null;
  const seri = await fetchPriceSeries(asset, nowMs - 20 * 86400000, nowMs);
  if (!seri) return null;
  const bugun = trDateStr(nowMs);
  let sonGun = null;
  for (const k of Object.keys(seri)) {
    if (k >= bugun) continue;                 // bugünün barı kapanış sayılmaz
    if (sonGun === null || k > sonGun) sonGun = k;
  }
  if (sonGun === null) return null;
  const p = seri[sonGun];
  if (!(p > 0)) return null;
  // 17 Kas 2026 (Orçun: "Tüm varlıkların en son kapanış fiyatı üzerinden … istisnasız"):
  // hafta sonu son seansın değişimi için aynı seriden BİR ÖNCEKİ bar da (tarihiyle).
  // Tarihi politika doğrular (oncekiIslemGunu); tutmazsa yazılmaz.
  let oncekiGun = null;
  for (const k of Object.keys(seri)) {
    if (k >= sonGun || !(seri[k] > 0)) continue;
    if (oncekiGun === null || k > oncekiGun) oncekiGun = k;
  }
  return { priceNative: p, sessionDate: sonGun,
           oncekiPriceNative: oncekiGun ? seri[oncekiGun] : null, oncekiSessionDate: oncekiGun };
}

// Ana fonksiyon. nowMs enjekte edilebilir (test için); varsayılan şu an.
export async function fetchMonthOpenPrice(asset, nowMs = Date.now()) {
  const type = asset?.type;
  const name = asset?.name;
  if (!type || !name) return null;

  // Hedef: içinde bulunulan ayın 1'i 00:00 TR
  const trNow = new Date(nowMs + 3 * 3600000);
  const targetMs = monthStartMs(trNow.getUTCFullYear(), trNow.getUTCMonth());
  const targetTRDate = trDateStr(targetMs); // örn "2026-07-01"

  try {
    // ── KRİPTO: 7/24 → 1'i 00:00 TR barının OPEN'ı (kapanış kavramı yok) ──
    if (type === 'Kripto') {
      const binanceSym = BINANCE_SYMBOLS[name.toUpperCase()];
      if (!binanceSym) return null;
      for (const host of ['https://api.binance.com', 'https://data-api.binance.vision']) {
        const data = await fetchJson(`${host}/api/v3/klines?symbol=${binanceSym}&interval=1h&startTime=${targetMs}&limit=1`);
        if (Array.isArray(data) && data.length > 0 && parseFloat(data[0][1]) > 0) {
          const openUSDT = parseFloat(data[0][1]);
          // Ay başı kuru (1'i 00:00 TR'den önceki son USDTRY kapanışı) — bugünün kuru DEĞİL.
          const { fx: usdTry, kaynak: fxKaynak } = await fetchAyBasiKuru(targetMs);
          const tl = usdTLYuvarla(openUSDT * usdTry);
          return { priceTL: tl, priceNative: tl,
                   refCurrency: 'TRY', refFx: Math.round(usdTry * 10000) / 10000, fxKaynak,
                   barDate: trDateStr(data[0][0]), source: `binance/${host.includes('vision') ? 'vision' : 'primary'}` };
        }
      }
      return null;
    }

    // ── BIST / YHisse / Emtia / Döviz: 1'inden GERİYE son kapanış ──
    // 2 aylık pencere: ay başı uzun bir bayrama denk gelse bile önceki kapanışı yakalar.
    let yahooSym, isUS = false, isCommodity = false, commodityInfo = null;
    if (type === 'BIST')       { yahooSym = bistYahooSembol(name); }
    else if (type === 'YHisse'){ yahooSym = name.toUpperCase(); isUS = true; }
    else if (type === 'Doviz') { yahooSym = CURRENCY_SYMBOLS[name.toUpperCase()]; }
    else if (type === 'Emtia') { commodityInfo = COMMODITY_SYMBOLS[name]; isCommodity = true; yahooSym = commodityInfo?.symbol; }
    else if (type === 'Fon')   { /* TEFAS — aşağıda ayrı ele alınır */ }
    else return null;

    // ── FON: AY BAŞI REFERANSI KENDİ GEÇMİŞ ARŞİVİMİZDEN ──────────────────
    // ESKİDEN burada koşulsuz `null` dönülüyordu ("TEFAS geçmiş NAV sunmaz").
    // O doğruydu — 31 Tem 2026'da kendi arşivimiz canlıya alınana kadar.
    // `assetCapabilities` o gün `Fon.hasHistoricalSeries: true` oldu ve
    // `fetchPriceSeries` arşivi kullanmaya başladı, ama BU fonksiyon güncellenmedi.
    //
    // Sonuç sahada ölçüldü (1 Eyl 2026, gerçek portföy): 30 varlığın 10'u fon
    // ve ayın 1'i dışındaki HER GÜN cari ay Portföy Geliri'nin dışında kalıyordu.
    // Kullanıcı portföyünün üçte birini içermeyen bir "aylık gelir" görüyordu;
    // tek işaret `≈` idi. Oysa referans veri o an arşivde MEVCUTTU (10/10 fon).
    //
    // Kural aynı kalıyor: veri yoksa uydurma yok → null. Değişen tek şey,
    // artık VAR OLAN veriye bakılması.
    // Altın sertifikası da kendi arşivimizden (Yahoo'da yok) — 8 Eki 2026.
    const arsivli = type === 'Fon' || (type === 'BIST' && YAHOO_DISI_BIST.has(String(name).toUpperCase()));
    if (arsivli) {
      const arsiv = await fetchFonArsivi(name, targetMs - 15 * 86400000, nowMs);
      if (!arsiv) return null;
      // Ayın 1'inden ÖNCEKİ son NAV — diğer tiplerle aynı tanım.
      let bestKey = null;
      for (const k of Object.keys(arsiv)) {
        if (k >= targetTRDate) continue;
        if (bestKey === null || k > bestKey) bestKey = k;
      }
      if (bestKey === null) return null;
      // Bayatlık kapısı: diğer tiplerdeki ~10 günlük sınırın aynısı. Fon
      // arşivi yeni açıldıysa (yeni fon) veya güncelleyici durduysa referans
      // sessizce eskiye kaymasın.
      const barMs = Date.UTC(+bestKey.slice(0, 4), +bestKey.slice(5, 7) - 1, +bestKey.slice(8, 10), 0, 0) - 3 * 3600000;
      const gapDays = (targetMs - barMs) / 86400000;
      if (gapDays < 0 || gapDays > 10) return null;
      const nav = Math.round(arsiv[bestKey] * 1000000) / 1000000;
      return { priceTL: nav, priceNative: nav, refCurrency: 'TRY',
               barDate: bestKey, source: type === 'Fon' ? 'fon-arsiv' : 'sertifika-arsiv' };
    }

    if (!yahooSym) return null;

    // AY BAŞI referansı = ayın 1'inden ÖNCEKİ son RESMİ KAPANIŞ.
    // Bunun için GÜNLÜK bar (interval=1d) doğru kaynaktır: günün resmi kapanışını
    // verir. 1h bar gün-içi son saati (BIST 17:00, CME 23:00) döndürüp kapanışı
    // kaçırıyordu (ASELS 359 vs gerçek 371). Ay başı haftalar öncesi olduğundan
    // günlük barlar DOLUDUR — 17 Tem'deki "güncel gün NULL" riski burada yok.
    // Yine de güvenlik: günlük boş dönerse 1h'e düş (pickLastCloseBefore ikisinde de çalışır).
    const fetchBar = async (interval) => {
      const d = await fetchJson(
        `https://query1.finance.yahoo.com/v8/finance/chart/${yahooSym}?interval=${interval}&range=2mo&_=${Date.now()}`,
        { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } }
      );
      const res = d?.chart?.result?.[0];
      return res ? pickLastCloseBefore(res, targetMs) : null;
    };
    let bar = await fetchBar('1d');
    let barSource = 'yahoo/1d';
    if (!bar) { bar = await fetchBar('1h'); barSource = 'yahoo/1h-fallback'; }
    if (!bar) return null;

    // Tarih doğrulama: referans barı, ay başından en fazla ~10 gün geride olmalı.
    // (Uzun bayram + hafta sonu = ~9 gün. Daha fazlası → veri şüpheli, reddet.)
    const gapDays = (targetMs - bar.ms) / 86400000;
    if (gapDays < 0 || gapDays > 10) return null;

    const nativeClose = Math.round(bar.close * 10000) / 10000;

    // YHisse: native USD; TL için ay başı kuru (aynı hedef ana göre) gerekli
    if (isUS) {
      const { fx, kaynak: fxKaynak } = await fetchAyBasiKuru(targetMs); // bar yoksa canlı kur (yaklaşık)
      return { priceTL: Math.round(nativeClose * fx * 100) / 100, priceNative: nativeClose,
               refCurrency: 'USD', refFx: Math.round(fx * 10000) / 10000, fxKaynak,
               barDate: trDateStr(bar.ms), source: barSource };
    }

    // Emtia: USD ons → TL çevrim, GÜNCEL fiyatla AYNI helper
    if (isCommodity) {
      // Ay başı kuru: USD kapanışıyla AYNI tarihli USDTRY günlük barı (YHisse ile aynı
      // seçim). Eskiden bugünün kuru kullanılıyordu → ay başı TL değeri şişiyordu.
      const { fx: usdTry, kaynak: fxKaynak } = await fetchAyBasiKuru(targetMs);
      // SPOT BAZI — cari fiyat, gün açılışı ve grafikle AYNI oran. Bilinçli olarak
      // BUGÜNÜN k'sı: geçmiş spot kaynağı yok; aynı k cari fiyata da uygulandığı
      // için ay içi değişim vadeli değişimine eşit kalır (bkz. getSpotRatio notu).
      const k = await getSpotRatio(commodityInfo.symbol);
      const tl = commodityUsdToTL(nativeClose * k, commodityInfo, usdTry);
      if (tl == null) return null;
      return { priceTL: tl, priceNative: tl, refCurrency: 'TRY', refFx: Math.round(usdTry * 10000) / 10000, fxKaynak,
               barDate: trDateStr(bar.ms), source: barSource + '+commodity' };
    }

    // BIST + Döviz: zaten TL
    return { priceTL: nativeClose, priceNative: nativeClose, refCurrency: 'TRY',
             barDate: trDateStr(bar.ms), source: barSource };

  } catch (e) {
    devLog('fetchMonthOpenPrice hata:', name, e?.message);
    return null;
  }
}


// ═══════════════════════════════════════════════════════════════════════════
// FİYAT DİZİSİ — grafik için, ilk işlemden bugüne günlük TL fiyat
//
// Kapsam v2 §9c: Grafik kullanıcının portföyü girdiği günden başlar. Bu fonksiyon
// bir varlığın fromMs'den bugüne GÜNLÜK TL fiyat dizisini piyasa geçmişinden çeker.
// SNAPSHOT DEĞİL — kaynağı piyasa verisi, kullanıcının açmasına bağlı değil.
// Kullanıcı 3 gün açmasa da, açtığında o 3 günün gerçek fiyatı buradan gelir.
//
// period1/period2 doğrulandı (diag-range): Yahoo iş günü barları, Binance 7/24.
// Hafta sonu/tatil boş → grafik motoru (computeLifetimeSeries) son fiyatı taşır.
//
// Dönüş: { 'YYYY-MM-DD': priceTL, ... } | null
// ═══════════════════════════════════════════════════════════════════════════
export async function fetchPriceSeries(asset, fromMs, nowMs = Date.now()) {
  const type = asset?.type, name = asset?.name;
  if (!type || !name) return null;
  const p1 = Math.floor(fromMs / 1000);
  const p2 = Math.floor(nowMs / 1000) + 86400;
  const trDay = (ms) => {
    const d = new Date(ms + 3 * 3600000);
    return `${d.getUTCFullYear()}-${String(d.getUTCMonth()+1).padStart(2,'0')}-${String(d.getUTCDate()).padStart(2,'0')}`;
  };

  // USD noktalarını nokta tarihli kurla TL'ye çevirir (seriKurSec). Kur serisi tek istek.
  const usdSeriyiTLye = async (usd, cevir) => {
    const gunler = Object.keys(usd).sort();
    if (gunler.length === 0) return null;
    const canli = await fetchUsdTry();
    const fxRes = await fetchKurSerisi(p1 - 10 * 86400, p2);
    const bugun = trDay(Date.now());
    const kur = seriKurSec(gunler, fxRes, nowMs, canli, trDay(nowMs) === bugun ? bugun : null);
    const out = {};
    for (const g of gunler) { const tl = cevir(usd[g], kur[g].fx); if (tl != null) out[g] = tl; }
    return Object.keys(out).length > 0 ? out : null;
  };

  try {
    // ── KRİPTO: Binance klines (7/24) ──
    if (type === 'Kripto') {
      const sym = BINANCE_SYMBOLS[name.toUpperCase()];
      if (!sym) return null;
      for (const host of ['https://api.binance.com', 'https://data-api.binance.vision']) {
        const data = await fetchJson(`${host}/api/v3/klines?symbol=${sym}&interval=1d&startTime=${fromMs}&limit=1000`);
        if (Array.isArray(data) && data.length > 0) {
          const usd = {};
          for (const k of data) {
            const close = parseFloat(k[4]);
            if (close > 0) usd[trDay(k[0])] = close;
          }
          return await usdSeriyiTLye(usd, (c, fx) => usdTLYuvarla(c * fx));
        }
      }
      return null;
    }

    // ── FON: KENDİ GEÇMİŞ ARŞİVİMİZ ──
    // TEFAS geçmiş NAV sunmuyor; biz her gün biriktiriyoruz (update_fon.py →
    // GitHub Actions → gecmis/{KOD}.json). Arşiv olmadan grafik motoru fiyatı
    // olmayan günler için "son bilineni taşı" kuralını uyguluyordu; fonun
    // elindeki tek fiyat BUGÜNKÜ fiyat olduğu için geçmişteki her gün bugünün
    // fiyatıyla değerleniyordu — sadece TEFAS'tan oluşan bir portföyde grafik
    // dümdüz çiziliyordu (30 Tem 2026'da sahada gözlendi).
    if (type === 'Fon') {
      // `asset.name` sade fon kodudur (App.js'te TEFAS_FONLAR[0] ile eşleşiyor).
      // 1994 fonun tamamı 3 karakter, harf/rakam. Beklenmedik bir değerle URL
      // kurup istek atmıyoruz.
      // Arşiv okuma TEK YERDE (fetchFonArsivi) — ay başı referansı da aynı
      // dosyadan türer, böylece "seri" ve "ay başı" ASLA ayrışamaz.
      return fetchFonArsivi(name, fromMs, nowMs);
    }

    // ── ALTIN SERTİFİKASI: Yahoo'da yok → kendi arşivimiz (8 Eki 2026) ──
    if (type === 'BIST' && YAHOO_DISI_BIST.has(String(name).toUpperCase())) return fetchFonArsivi(name, fromMs, nowMs);

    // ── BIST / YHisse / Emtia / Döviz: Yahoo period1/period2 ──
    let yahooSym, isUS = false, commodityInfo = null;
    if (type === 'BIST')        yahooSym = bistYahooSembol(name);
    else if (type === 'YHisse'){ yahooSym = name.toUpperCase(); isUS = true; }
    else if (type === 'Doviz')  yahooSym = CURRENCY_SYMBOLS[name.toUpperCase()];
    else if (type === 'Emtia') { commodityInfo = COMMODITY_SYMBOLS[name]; yahooSym = commodityInfo?.symbol; }
    else return null; // Nakit (fiyatı sabit, seriye ihtiyaç yok) ve bilinmeyen tipler
    if (!yahooSym) return null;

    const data = await fetchJson(
      `https://query1.finance.yahoo.com/v8/finance/chart/${yahooSym}?interval=1d&period1=${p1}&period2=${p2}`,
      { headers: { 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json' } }
    );
    const r = data?.chart?.result?.[0];
    if (!r) return null;
    const ts = r.timestamp || [], cl = r.indicators?.quote?.[0]?.close || [];
    if (ts.length === 0) return null;

    // YHisse ve Emtia: her nokta KENDİ tarihinin kuruyla (seriKurSec; 30 Kas 2026). Eskiden
    // "ay boyu tek kur" (bugünün kuru) kullanılıyordu → arşivlenen ay gelirinde kur etkisi yoktu.
    // USD kapanışı fetchMonthOpenPrice ile aynı yuvarlamayla (4 hane) → ay başı noktası kuruşu
    // kuruşuna aynı.
    // SPOT BAZI — GRAFİK SÜREKLİLİĞİ İÇİN ZORUNLU. Geçmiş seri vadeli, cari
    // fiyat spot kalırsa son noktada ~%1'lik yapay basamak oluşur. Aynı k
    // uygulandığı için seri ile cari fiyat aynı bazda kalır. k bugünün oranı (PR #722 kararı).
    const kSeri = commodityInfo ? await getSpotRatio(commodityInfo.symbol) : 1;

    const out = {}, usd = {};
    for (let i = 0; i < ts.length; i++) {
      const close = cl[i];
      if (close == null || !(close > 0)) continue;
      const key = trDay(ts[i] * 1000);
      if (isUS || commodityInfo) usd[key] = Math.round(close * 10000) / 10000;
      else out[key] = Math.round(close * 100) / 100; // BIST/Döviz zaten TL
    }
    if (isUS) return await usdSeriyiTLye(usd, (c, fx) => Math.round(c * fx * 100) / 100);
    if (commodityInfo) return await usdSeriyiTLye(usd, (c, fx) => commodityUsdToTL(c * kSeri, commodityInfo, fx));
    return Object.keys(out).length > 0 ? out : null;

  } catch (e) {
    devLog('fetchPriceSeries hata:', name, e?.message);
    return null;
  }
}
