// ─── MERKEZİ PİYASA POLİTİKASI ───────────────────────────────────────────
// FÖY'de "bir fiyatın gelmesi" ile "o fiyatın portföye yazılabilmesi" iki ayrı
// karardır. Bu dosya ikinci kararın TEK otoritesidir.
//
// Tasarım ilkeleri:
//  1. Saf fonksiyonlar — `nowMs` daima dışarıdan enjekte edilebilir (test edilebilirlik).
//  2. Cihazın yerel saati ASLA kullanılmaz. Her varlık türü kendi eksenine bağlıdır:
//       BIST/Fon → Europe/Istanbul   |   YHisse → America/New_York
//       Emtia    → CME Globex (ET ekseni, TR günü miladı)
//       Doviz    → FX haftası (ET ekseni, TR günü miladı)
//       Kripto   → 7/24, TR 00:00 miladı
//  3. `refSessionDate` bir TAKVİM GÜNÜ değil, bir İŞLEM SEANSI kimliğidir.
//     Tatilde takvim günü ilerler, seans ilerlemez → referans kendiliğinden
//     "bugüne ait değil" olur → UI değişimi gizler. Eski `dayOpenDate === todayStr`
//     kontrolünün kırılgan olmasının sebebi bu ayrımın olmamasıydı.
//  4. Günlük değişim, varlığın KENDİ para birimindeki (`native`) fiyatından
//     hesaplanır. TL çevrimi ayrı bir katmandır ve politikaya tabi DEĞİLDİR:
//     portföyün TL değeri kapalı piyasada da canlı kurla oynar (onaylı davranış),
//     ama varlığın günlük yüzdesi/tutarı kur yüzünden oynayamaz.

import { dovizNakitMi, fiyatKimligi, kimligiGeriAl } from './nakitDoviz.js';
import { mevduatFiyatla, mevduatBirimi, birimTarihte, tarihEkle, kosulHatasi } from './mevduat.js';

// ── Sabitler ──────────────────────────────────────────────────────────────
const TR_OFFSET_MS = 3 * 3600000; // Europe/Istanbul — sabit UTC+3, DST yok
const MIN = 60000;
const DAY_MS = 86400000;

export const SESSION = {
  LIVE:        'live',        // fiyat yazılabilir, referans kilitlenebilir, değişim görünür
  AFTER_CLOSE: 'afterClose',  // fiyat donuk, aynı seansın değişimi görünmeye devam eder
  PRE_OPEN:    'preOpen',     // son kayıtlı değer korunur, değişim gizli
  CLOSED:      'closed',      // son kayıtlı değer korunur, değişim gizli
  UNKNOWN:     'unknown',     // takvim bilinmiyor → fiyat akar, değişim gizli (güvenli varsayılan)
  NA:          'na',          // politika dışı (Nakit)
};

// ── Zaman bölgesi yardımcıları ────────────────────────────────────────────
function nthSundayUTC(year, monthIndex0, n) {
  let count = 0;
  for (let day = 1; day <= 31; day++) {
    const d = new Date(Date.UTC(year, monthIndex0, day));
    if (d.getUTCMonth() !== monthIndex0) break;
    if (d.getUTCDay() === 0) { count++; if (count === n) return day; }
  }
  return null;
}

// ABD yaz saati — Mart'ın 2. Pazar'ı 02:00 yerel → Kasım'ın 1. Pazar'ı 02:00 yerel
export function isUsDST(nowMs) {
  const year = new Date(nowMs).getUTCFullYear();
  const dstStart = Date.UTC(year, 2, nthSundayUTC(year, 2, 2), 7, 0, 0);  // 02:00 EST = 07:00 UTC
  const dstEnd   = Date.UTC(year, 10, nthSundayUTC(year, 10, 1), 6, 0, 0); // 02:00 EDT = 06:00 UTC
  return nowMs >= dstStart && nowMs < dstEnd;
}

function etOffsetMs(nowMs) {
  return (isUsDST(nowMs) ? -4 : -5) * 3600000;
}

// Bir ofsete göre "duvar saati" parçalarını çıkarır — cihaz TZ'sinden tamamen bağımsız.
function wallParts(nowMs, offsetMs) {
  const d = new Date(nowMs + offsetMs);
  const y = d.getUTCFullYear();
  const m = d.getUTCMonth() + 1;
  const day = d.getUTCDate();
  return {
    year: y,
    dow: d.getUTCDay(),                                  // 0=Pazar, 6=Cumartesi
    min: d.getUTCHours() * 60 + d.getUTCMinutes(),       // gün içi dakika
    dateStr: `${y}-${String(m).padStart(2, '0')}-${String(day).padStart(2, '0')}`,
  };
}

export function getTRParts(nowMs) { return wallParts(nowMs, TR_OFFSET_MS); }
export function getETParts(nowMs) { return wallParts(nowMs, etOffsetMs(nowMs)); }

// Cihaz TZ'sinden bağımsız TR tarihi — App.js'teki getLocalDateStr'in güvenli muadili.
export function getTRDateStr(nowMs = Date.now()) { return getTRParts(nowMs).dateStr; }

// ── Takvimler ─────────────────────────────────────────────────────────────
// Yıl bazında tanımlı. Bilinmeyen yıl → 'unknown' (sessizce "açık" VEYA "tatil"
// varsayımı YOK): fiyat akmaya devam eder, günlük değişim gizlenir.

const BIST_HOLIDAYS = {
  2026: new Set([
    '2026-01-01',                                                  // Yılbaşı
    '2026-03-20', '2026-03-21', '2026-03-22',                      // Ramazan Bayramı (19 arife → BIST_EARLY_CLOSE)
    '2026-04-23',                                                  // Ulusal Egemenlik ve Çocuk Bayramı
    '2026-05-01',                                                  // Emek ve Dayanışma Günü
    '2026-05-19',                                                  // Atatürk'ü Anma, Gençlik ve Spor Bayramı
    '2026-05-27', '2026-05-28', '2026-05-29', '2026-05-30',        // Kurban Bayramı (26 arife → BIST_EARLY_CLOSE)
    '2026-07-15',                                                  // Demokrasi ve Milli Birlik Günü
    '2026-08-30',                                                  // Zafer Bayramı
    '2026-10-29',                                                  // Cumhuriyet Bayramı (28 arife → BIST_EARLY_CLOSE)
  ]),
  2027: new Set([
    '2027-01-01',
    '2027-03-09', '2027-03-10', '2027-03-11',                      // Ramazan Bayramı
    '2027-04-23',
    '2027-05-01',
    '2027-05-16', '2027-05-17', '2027-05-18', '2027-05-19',        // Kurban Bayramı + 19 Mayıs
    '2027-07-15',
    '2027-08-30',
    '2027-10-29',
  ]),
};

// BIST yarım gün (bayram arifesi) — seans VAR ama öğlen biter. Değer: TR ekseninde kapanış dakikası.
// 28 Eki 2026'da ölçüldü (Orçun: "FÖY BIST Hisse ve Fon fiyatlarını güncellemiyor"): arifeler
// BIST_HOLIDAYS'te TAM tatil yazılıydı; bistStatus günü CLOSED'a düşürdü, canApplyNativePrice
// fiyat yazmadı → BIST ve TEFAS fon değeri bütün gün dünde dondu. CME'nin 7 Eyl dersiyle aynı sınıf.
// 760 = 12:40 TR (sürekli işlem ~12:30, kapanış seansıyla birlikte). Saat birkaç dakika şaşsa da
// sonuç güvenlidir: gün LIVE→AFTER_CLOSE'a geçer, ikisinde de cari fiyat yazılabilir.
// ⚠️ 2027 satırları Borsa İstanbul'un 2027 takvimi yayımlanınca doğrulanacak.
const BIST_EARLY_CLOSE = {
  2026: new Map([
    ['2026-03-19', 760], // Ramazan Bayramı arifesi
    ['2026-05-26', 760], // Kurban Bayramı arifesi
    ['2026-10-28', 760], // Cumhuriyet Bayramı arifesi
  ]),
  2027: new Map([
    ['2027-03-08', 760], // Ramazan Bayramı arifesi
    ['2027-10-28', 760], // Cumhuriyet Bayramı arifesi
  ]),
};

const US_EQUITY_HOLIDAYS = {
  2026: new Set([
    '2026-01-01', '2026-01-19', '2026-02-16', '2026-04-03',
    '2026-05-25', '2026-06-19', '2026-07-03', '2026-09-07',
    '2026-11-26', '2026-12-25',
  ]),
  2027: new Set([
    '2027-01-01', '2027-01-18', '2027-02-15', '2027-03-26',
    '2027-05-31', '2027-06-18', '2027-07-05', '2027-09-06',
    '2027-11-25', '2027-12-24',
  ]),
};

// CME Globex — ABD hisse takvimiyle AYNI DEĞİLDİR.
// Good Friday'de CME kapalı, ama Juneteenth/Columbus gibi bazı günlerde işlem sürer.
// Bu yüzden ayrı tanımlanır (Tuna'nın kuralı: emtiayı ABD hisse tatiline bağlama).
// ── CME metal takvimi: TAM KAPANIŞ ile ERKEN KAPANIŞ AYRI ────────────────
// 7 Eylül 2026'da ölçüldü: tek bir CME_HOLIDAYS kümesi vardı ve içindeki her
// tarih TAM KAPANIŞ sayılıyordu. Labor Day'de COMEX metalleri 13:30 CT'ye
// kadar işlem görürken uygulama piyasayı kapalı sanıp gram altın fiyatını
// dondurdu — Yahoo o sırada 10 dakikalık taze fiyat veriyordu.
//
// Tablodaki on tarihin YEDİSİ aslında erken kapanış. Türk kullanıcı için bu
// fark büyük: 13:30 CT = 21:30 TR, yani erken kapanış günlerinde piyasa
// Türkiye'nin bütün gündüzü boyunca AÇIK. O günleri kapalı saymak, kullanıcının
// uyanık olduğu her saat fiyatı dondurmak demekti.
//
// Emtiada günlük referans miladı TR 00:00'dır (settlement değil), bu yüzden
// erken kapanış günleri referans üretimi açısından normal günlerden farklı
// değildir — yalnız seans daha erken biter.

// Tam kapanış — o gün HİÇ işlem yok.
// Good Friday: CME kendi duyurusunda "No trading for Friday April 3 trade date".
const CME_FULL_CLOSED = {
  2026: new Set(['2026-01-01', '2026-04-03', '2026-12-25']),
  2027: new Set(['2027-01-01', '2027-03-26', '2027-12-25']),
};

// Erken kapanış — seans VAR ama kısa. Değer: ET ekseninde kapanış dakikası.
//   870 = 14:30 ET (13:30 CT) · 780 = 13:00 ET (12:00 CT)
// ⚠️ CME resmî saatleri her tatilden ~2 hafta önce yayımlıyor; bu tablo ikincil
// kaynaklara dayanıyor. Saat birkaç saat şaşsa bile sonuç güvenlidir: gün
// LIVE→AFTER_CLOSE'a geçer, ikisinde de cari fiyat yazılabilir. Eskiden olduğu
// gibi bütün günü CLOSED'a düşürmez.
const CME_EARLY_CLOSE = {
  2026: new Map([
    ['2026-01-19', 870], // MLK
    ['2026-02-16', 870], // Presidents Day
    ['2026-05-25', 870], // Memorial Day
    ['2026-06-19', 780], // Juneteenth (Cuma)
    ['2026-07-03', 780], // Independence Day (gözlemlenen, Cuma)
    ['2026-09-07', 870], // Labor Day  ← 7 Eyl 2026 olayının tarihi
    ['2026-11-26', 870], // Thanksgiving
  ]),
  2027: new Map([
    ['2027-01-18', 870], ['2027-02-15', 870], ['2027-05-31', 870],
    ['2027-06-18', 780], ['2027-07-05', 780], ['2027-09-06', 870],
    ['2027-11-25', 870], ['2027-12-24', 780],
  ]),
};

// → true (tatil) | false (tatil değil) | null (yıl bilinmiyor)
function holidayLookup(map, year, dateStr) {
  const set = map[year];
  if (!set) return null;
  return set.has(dateStr);
}

// ── Referans para birimi ──────────────────────────────────────────────────
// YALNIZCA YHisse native USD'dir. Diğer her şeyde kaynağın uygulamaya sunduğu
// fiyat zaten TL'dir (gram altın TL, TEFAS NAV TL, kur TL, kripto TL) — bunları
// yeni bir sembole/para birimine dönüştürmüyoruz.
//
// Gram altında kur etkisinin günlük değişime DAHİL olması bilinçli bir karardır:
// Türk kullanıcı için gram altının günlük hareketi kur dahil bir sayıdır.
// ABD hissesinde ise kur, hissenin performansı değil çevrim gürültüsüdür.
export function getRefCurrency(assetType) {
  return assetType === 'YHisse' ? 'USD' : 'TRY';
}

// ── Seans hesapları ───────────────────────────────────────────────────────

// BIST + TEFAS Fon — Europe/Istanbul
// 'pre' sınırı 10:10: seans 10:00'da açılsa da canlı veri ~10:10'da düşüyor ve
// Yahoo'nun previousClose'u ilk dakikalarda henüz "devrilmemiş" olabiliyor.
// TEFAS NAV'ları da 10:10 civarı yayınlanır → aynı kapı.
function bistStatus(trp) {
  if (trp.dow === 0 || trp.dow === 6) return { session: SESSION.CLOSED, sessionDate: trp.dateStr };
  const hol = holidayLookup(BIST_HOLIDAYS, trp.year, trp.dateStr);
  if (hol === null)  return { session: SESSION.UNKNOWN, sessionDate: trp.dateStr };
  if (hol === true)  return { session: SESSION.CLOSED,  sessionDate: trp.dateStr };
  if (trp.min < 610)  return { session: SESSION.PRE_OPEN,    sessionDate: trp.dateStr }; // 00:00–10:10
  const kapanis = BIST_EARLY_CLOSE[trp.year]?.get(trp.dateStr) ?? 1080;                   // arife: 12:40
  if (trp.min < kapanis) return { session: SESSION.LIVE,     sessionDate: trp.dateStr }; // 10:10–18:00
  return { session: SESSION.AFTER_CLOSE, sessionDate: trp.dateStr };                     // 18:00–24:00
}

// YHisse/ETF — America/New_York ekseni.
// sessionDate ET takvim günüdür (TR günü DEĞİL) — Tuna'nın "yalnızca Türkiye
// gününe/saatine göre karar verme" kuralı.
// afterClose penceresi TR gece yarısında biter: yazın kapanış 16:00 ET = 23:00 TR
// (1 saat afterClose). Kışın 16:00 ET = 00:00 TR: kapanış anı zaten ertesi TR
// gününe düştüğü için afterClose ET gece yarısına (08:00 TR) kadar sürer
// (11 Kas 2026'da test ile görüldü; eski not "sıfır uzunlukta" diyordu).
// Böylece "ertesi TR gününde, yeni ABD seansı açılana kadar değişim render edilmez".
function usEquityStatus(nowMs, etp, trp) {
  if (etp.dow === 0 || etp.dow === 6) return { session: SESSION.CLOSED, sessionDate: etp.dateStr };
  const hol = holidayLookup(US_EQUITY_HOLIDAYS, etp.year, etp.dateStr);
  if (hol === null) return { session: SESSION.UNKNOWN, sessionDate: etp.dateStr };
  if (hol === true) return { session: SESSION.CLOSED,  sessionDate: etp.dateStr };

  if (etp.min < 570)  return { session: SESSION.PRE_OPEN, sessionDate: etp.dateStr };  // 00:00–09:30 ET
  if (etp.min < 960)  return { session: SESSION.LIVE,     sessionDate: etp.dateStr };  // 09:30–16:00 ET

  // 16:00–24:00 ET → afterClose, ama yalnızca TR günü kapanış anının TR günüyle aynıysa.
  const closeMs   = nowMs - (etp.min - 960) * MIN;        // bugünkü 16:00 ET anı
  const closeTRDay = getTRParts(closeMs).dateStr;
  if (trp.dateStr === closeTRDay) {
    return { session: SESSION.AFTER_CLOSE, sessionDate: etp.dateStr };
  }
  // TR gece yarısı geçildi → yeni ABD seansı açılana kadar değişim yok
  return { session: SESSION.PRE_OPEN, sessionDate: etp.dateStr };
}

// Emtia — CME Globex takvimi (ET ekseni), referans miladı TR 00:00.
// Seans ekseni ile referans ekseni KASTEN farklıdır: Türk kullanıcı gram altını
// TR günü üzerinden düşünür. Bu yüzden sessionDate = TR tarihidir.
// CME haftası: Pazar 18:00 ET → Cuma 17:00 ET, günlük ara 17:00–18:00 ET.
// CME'nin o ET günündeki kapanış dakikası (ET gün içi): erken kapanış günü takvimden, yoksa 17:00.
function cmeKapanisDakikasi(etp) {
  const erken = CME_EARLY_CLOSE[etp.year]?.get(etp.dateStr);
  return erken !== undefined ? erken : 1020;
}

// ── KAPANIŞIN KESİNLEŞME ANI (29 Kas 2026) ───────────────────────────────
// Takvimsiz tiplerde (Emtia, Döviz) `gun` seansının kapanış barı ne zaman kesin sayılır:
// o ET gününün kapanışı (CME erken kapanışı dahil; FX 17:00 ET) + 60 dakika. Bu andan
// önce yazılan kapanış GEÇİCİDİR: kilitlenmez, kesinleşince bir kez yeniden yazılır
// (kapanisTazelemeGerekli). Kaynağın günlük barı uzlaşma fiyatıyla geç kesinleşebilir.
export const KAPANIS_KESINLESME_DK = 60;
export function kapanisKesinlesmeAni(type, gun) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(gun || ''))) return null;
  const [y, m, d] = String(gun).split('-').map(Number);
  const kapanisDk = type === 'Emtia' ? cmeKapanisDakikasi({ year: y, dateStr: gun }) : 1020;
  const yerelGeceYarisi = Date.UTC(y, m - 1, d);
  const ofset = etOffsetMs(yerelGeceYarisi + 20 * 3600000); // o günün öğleden sonrası
  return yerelGeceYarisi + kapanisDk * MIN - ofset + KAPANIS_KESINLESME_DK * MIN;
}

// Yazılmış kapanış hâlâ geçici mi ve artık kesinleşmiş değeri yazma zamanı mı?
// Yalnız `kapanisYazimAni` taşıyan kayıtlar için (eski kayıtlarda alan yok → kilit aynen sürer).
export function kapanisKesinlesmeBekliyor(asset, nowMs = Date.now()) {
  if (!asset) return false;
  if (dovizNakitMi(asset)) asset = fiyatKimligi(asset);
  if (!TAKVIMSIZ_TIPLER.has(asset.type) || asset.type === 'Kripto') return false;
  const yazim = Number(asset.kapanisYazimAni);
  if (!(yazim > 0)) return false;
  const kesin = kapanisKesinlesmeAni(asset.type, asset.kapanisSeansDate);
  return kesin != null && yazim < kesin && nowMs >= kesin;
}

function commodityStatus(trp, etp) {
  // TR hafta sonu → kesin donuk (Tuna: "hafta sonu yeni değişim oluşturulmaz")
  // AMA hafta sonu CME'nin kapandığı ANDA başlar, TR gece yarısında değil (29 Kas 2026,
  // Orçun'un altını): kışın Cuma 17:00 ET = Cumartesi 01:00 TSİ. Aradaki saatte piyasa
  // işlem görürken CLOSED demek, yarım Cuma barını "kapanış" diye yazıp kilitliyordu
  // (gram altın 5.908,02 kaldı; kesin kapanış 5.954,93). O saat Cuma seansının devamıdır:
  // AFTER_CLOSE + Cuma'nın seans günü → canlı fiyat yazılır, Cuma değişimi görünür,
  // kapanış kilitlenmez. Yaz saatinde pencere yoktur (17:00 EDT = 00:00 TSİ).
  if (trp.dow === 0 || trp.dow === 6) {
    if (etp.dow === 5 && etp.min < cmeKapanisDakikasi(etp)) return { session: SESSION.AFTER_CLOSE, sessionDate: etp.dateStr };
    return { session: SESSION.CLOSED, sessionDate: trp.dateStr };
  }

  // TAM KAPANIŞ mı? (yıl bilinmiyorsa takvime güvenilmez → UNKNOWN)
  const tamKapali = holidayLookup(CME_FULL_CLOSED, etp.year, etp.dateStr);
  if (tamKapali === null) return { session: SESSION.UNKNOWN, sessionDate: trp.dateStr };
  if (tamKapali === true) return { session: SESSION.CLOSED,  sessionDate: trp.dateStr };

  // CME Globex açık mı?
  const etMin = etp.min;
  let cmeOpen;
  if (etp.dow === 6) cmeOpen = false;                       // ET Cumartesi
  else if (etp.dow === 0) cmeOpen = etMin >= 1080;          // ET Pazar 18:00'den sonra
  else if (etp.dow === 5) cmeOpen = etMin < 1020;           // ET Cuma 17:00'ye kadar
  else cmeOpen = !(etMin >= 1020 && etMin < 1080);          // günlük ara 17:00–18:00

  // ERKEN KAPANIŞ günü: seans normalden erken biter. Kapanışa kadar LIVE,
  // sonrasında AFTER_CLOSE — ikisinde de cari fiyat yazılabilir (bkz.
  // canApplyNativePrice). Bu satır olmadan gün ya tamamen CLOSED olurdu
  // (7 Eyl 2026 hatası) ya da erken kapanıştan sonra da LIVE görünürdü.
  const erkenKapanis = CME_EARLY_CLOSE[etp.year]?.get(etp.dateStr);
  if (erkenKapanis !== undefined) cmeOpen = cmeOpen && etMin < erkenKapanis;

  if (cmeOpen) return { session: SESSION.LIVE, sessionDate: trp.dateStr };
  // CME kapalı ama TR iş günü → o günün değişimi gece yarısına kadar sabit görünür.
  // (Erken kapanışlarda ve tatil arifelerinde devreye girer. Referansı olmayan yeni
  //  TR gününde canRenderDailyChange zaten refSessionDate uyuşmazlığından gizler.)
  return { session: SESSION.AFTER_CLOSE, sessionDate: trp.dateStr };
}

// Döviz — FX haftası (Pazar 17:00 ET → Cuma 17:00 ET). Borsa tatili kavramı yoktur;
// ABD tatilinde FX ince ama açıktır → hisse takvimine BAĞLANMAZ.
// TR ekseninde bu pencere pratikte "TR hafta içi"ne denk gelir.
function fxStatus(trp, etp) {
  // Emtia ile aynı (29 Kas 2026): hafta sonu FX'in kapandığı ANDA başlar (Cuma 17:00 ET).
  if (trp.dow === 0 || trp.dow === 6) {
    if (etp.dow === 5 && etp.min < 1020) return { session: SESSION.AFTER_CLOSE, sessionDate: etp.dateStr };
    return { session: SESSION.CLOSED, sessionDate: trp.dateStr };
  }
  const etMin = etp.min;
  let fxOpen;
  if (etp.dow === 6) fxOpen = false;
  else if (etp.dow === 0) fxOpen = etMin >= 1020;   // Pazar 17:00 ET açılış
  else if (etp.dow === 5) fxOpen = etMin < 1020;    // Cuma 17:00 ET kapanış
  else fxOpen = true;
  if (fxOpen) return { session: SESSION.LIVE, sessionDate: trp.dateStr };
  return { session: SESSION.AFTER_CLOSE, sessionDate: trp.dateStr };
}

// ── Ana politika fonksiyonu ───────────────────────────────────────────────
export function getAssetMarketStatus(asset, nowMs = Date.now()) {
  // Döviz nakdi (Nakit + nakitPB, 1.7.5) kurun piyasa durumunu taşır: FX haftası.
  // TL nakdi aşağıdaki NA dalında kalır (değişmedi).
  if (dovizNakitMi(asset)) return getAssetMarketStatus(fiyatKimligi(asset), nowMs);
  const type = asset?.type;
  const trp = getTRParts(nowMs);

  // Mevduat (1.7.5): piyasası yok, değeri vade takviminden gelir → Nakit gibi
  // politika dışı (fiyat yazımı ve kısmi kapsam için). Günlük değişimini ise
  // getDailyChange kendi dalında hesaplar (9 Kas, aşağıda): faiz takvimden,
  // USD/EUR'da kur etkisi kurun kendi seansından — o yüzden kurun seansı da taşınır.
  if (type === 'Mevduat') {
    const temel = { session: SESSION.NA, sessionDate: trp.dateStr, refCurrency: 'TRY', trDate: trp.dateStr };
    const pb = mevduatBirimi(asset);
    if (pb === 'TL') return temel;
    const kur = getAssetMarketStatus({ type: 'Doviz', name: pb }, nowMs);
    return { ...temel, kurSeans: kur.session, kurSeansTarihi: kur.sessionDate };
  }
  if (type === 'Nakit' || !type) {
    return { session: SESSION.NA, sessionDate: trp.dateStr, refCurrency: 'TRY', trDate: trp.dateStr };
  }
  if (type === 'Kripto') {
    // 7/24 — TR 00:00 miladı
    return { session: SESSION.LIVE, sessionDate: trp.dateStr, refCurrency: 'TRY', trDate: trp.dateStr };
  }

  const etp = getETParts(nowMs);
  let base;
  if (type === 'BIST' || type === 'Fon')  base = bistStatus(trp);
  else if (type === 'YHisse')             base = usEquityStatus(nowMs, etp, trp);
  else if (type === 'Emtia')              base = commodityStatus(trp, etp);
  else if (type === 'Doviz')              base = fxStatus(trp, etp);
  else                                    base = { session: SESSION.UNKNOWN, sessionDate: trp.dateStr };

  return { ...base, refCurrency: getRefCurrency(type), trDate: trp.dateStr };
}

// ── Kapılar ───────────────────────────────────────────────────────────────

// Native fiyat portföye yazılabilir mi?
//
// 'afterClose' DAHİLDİR ve bu kasıtlıdır: seansın resmî kapanış fiyatı, son canlı
// döngüden sonra oluşur. afterClose'da yazmayı yasaklarsak kullanıcı kapanış
// fiyatını değil, kapanıştan saniyeler önceki son örneklemeyi görür ve o gün için
// kalıcı olarak yanlış bir kapanışa saplanır. Kural "kapanınca SON SEANS FİYATI
// sabit kalır" — o fiyatı yakalayabilmek için afterClose'da yazmak gerekir.
// Kaynak (regularMarketPrice) kapanıştan sonra zaten sabittir; tekrar yazmak
// değeri oynatmaz, isPlausiblePrice de bozuk veriye karşı korur.
//
// 'preOpen' ve 'closed' HARİÇTİR: orada gelen her veri ya bayattır ya da başka
// bir seansa aittir.
//
// 'unknown'da yazılır — takvimi bilmemek geçerli canlı fiyatı dondurmayı gerektirmez.
export function canApplyNativePrice(asset, status) {
  if (!status) return false;
  // NOT (26 Tem): CLOSED bilinçli olarak DIŞARIDA. Kapalı piyasada kaynaktan akan
  // değere güvenilmez; "son kayıtlı değer korunur" sözleşmesi 10 testle korunuyor.
  // BİLİNEN AÇIK: uygulama seans içinde en son ne zaman açıldıysa kayıtlı fiyat
  // orada donuyor; hafta sonu kullanıcı resmî kapanış yerine gün içi bir fiyat
  // görebiliyor (26 Tem'de ölçüldü, grafikte ~%1 hayali fark). Doğru çözüm akan
  // fiyatı yazmak DEĞİL, TARİHİ DOĞRULANMIŞ önceki seans kapanışını yazmaktır
  // (applyPriceUpdate içindeki prevCloseNative/prevCloseSessionDate yolu). Ayrı
  // bir iş kalemi — bkz. DURUM.md.
  return status.session === SESSION.LIVE ||
         status.session === SESSION.AFTER_CLOSE ||
         status.session === SESSION.UNKNOWN ||
         status.session === SESSION.NA;
}

// Günün referansı (dayOpenNative) kilitlenebilir mi? YALNIZCA canlı seansta.
// 'unknown'da kilitlenmez → doğrulanmamış takvimle sahte referans üretilmez.
export function canLockDayOpen(asset, status) {
  if (!status) return false;
  return status.session === SESSION.LIVE;
}

// GEÇ KİLİT (16 Kas 2026, Orçun: "3 ay, 4 ay açmasam bile tüm varlık kategorilerinde
// ayrı ayrı ve toplamda günlük değişimler gösterilsin"). Referans eskiden YALNIZ canlı
// seansta kilitleniyordu; portföy o gün seans saatinde açılmadıysa (aylarca açılmayan
// portföy akşam açıldığında, ya da portföy akşam değiştirildiğinde) seans kapanışından
// sonra referans hiç kurulmuyor, BIST/Fon/ABD hissesinin günlük değişimi gece yarısına
// dek boş kalıyordu. Seans kapandıktan sonra (AFTER_CLOSE) da kilitlenir — ama YALNIZ
// tarihi doğrulanmış bir önceki kapanışla (applyPriceUpdate, referans bloğu). Tahmin yok.
export function canLockDayOpenAfterClose(asset, status) {
  if (!status) return false;
  return status.session === SESSION.AFTER_CLOSE;
}

// Günlük değişim ekranda render edilebilir mi? TEK OTORİTE.
export function canRenderDailyChange(asset, status) {
  if (!asset || !status) return false;
  if (status.session !== SESSION.LIVE && status.session !== SESSION.AFTER_CLOSE) return false;
  // Referans bu seansa ait olmalı — tatilde seans ilerlemediği için eski referans
  // otomatik olarak eşleşmez ve değişim gizlenir.
  if (!asset.refSessionDate || asset.refSessionDate !== status.sessionDate) return false;
  const open = parseFloat(asset.dayOpenNative);
  if (!(open > 0) || !isFinite(open)) return false;
  const cur = parseFloat(asset.unitPriceNative);
  if (!(cur > 0) || !isFinite(cur)) return false;
  return true;
}

// ── Hesap yardımcıları ────────────────────────────────────────────────────

// Miktarı boş olan varlıklarda (`quantity === 0`) örtük miktar.
// Kategori kartındaki şişme hatasının kökü, bu mantığın orada hiç olmamasıydı.
export function getEffectiveQty(asset) {
  const q = parseFloat(String(asset?.quantity ?? '0').replace(/,/g, '.')) || 0;
  if (q > 0) return q;
  const up = parseFloat(asset?.unitPrice) || 0;
  const v  = Number(asset?.value) || 0;
  if (up > 0 && v > 0) return v / up;
  return 0;
}

// ── MEVDUAT GÜNLÜK DEĞİŞİMİ (Orçun, 9 Kas 2026: "faiz ana paraya eklendiğinde o günkü
// değer artışı hem varlık akışını etkilesin hem de performansı etkilesin" · "kur
// oynamasını da kat") ─────────────────────────────────────────────────────────
// Önceden mevduat günlük değişime hiç girmiyordu: vade günü toplam faiz kadar artıyor,
// rozet bunu göstermiyordu; grafik son günü rozete hizaladığı için faizin sıçraması
// grafikte bir gün geriye ("dün"e) kayıyordu (services/portfolioHistory.js).
//
//   faiz  : dünkü birim değer vade takviminden (birimTarihte, takvim günü), bugünkü
//           birim fiyat motorunun yazdığı unitPriceNative. Bugünkü değer henüz
//           yazılmadıysa (açılışta fiyat turu bitmeden) null — sahte eksi yok (İ2).
//   kur   : USD/EUR'da dünkü kapanış kuru refFx (kurun seansına kilitli), bugünkü kur
//           unitPrice ÷ unitPriceNative. Kur piyasası kapalıysa ya da referans bu
//           seansa ait değilse kur etkisi 0 sayılır (döviz nakdiyle aynı kapı).
//   Değişim yoksa (TL mevduatta vade dışı her gün) null: Nakit gibi toplamdan ve
//   yüzde paydasından dışarıda kalır; yalnız hareket olan gün girer.
function mevduatGunlukDegisim(asset, status) {
  const k = asset?.mevduat;
  if (!k || kosulHatasi(k) || !status?.trDate) return null;
  const qty = getEffectiveQty(asset);
  if (!(qty > 0)) return null;
  const cur = parseFloat(asset.unitPriceNative);
  if (!(cur > 0) || !isFinite(cur)) return null;
  if (Math.abs(cur - birimTarihte(k, status.trDate)) > 1e-9) return null; // bugünkü değer henüz yazılmadı
  const open = birimTarihte(k, tarihEkle(status.trDate, -1));
  let fxRef = 1, fxLive = 1;
  if (mevduatBirimi(asset) !== 'TL') {
    const tl = parseFloat(asset.unitPrice);
    if (!(tl > 0) || !isFinite(tl)) return null;
    fxLive = tl / cur;
    const ref = parseFloat(asset.refFx);
    const kurAcik = status.kurSeans === SESSION.LIVE || status.kurSeans === SESSION.AFTER_CLOSE;
    fxRef = (kurAcik && ref > 0 && isFinite(ref) && asset.refSessionDate === status.kurSeansTarihi) ? ref : fxLive;
  }
  const openTL = qty * open * fxRef;
  const curTL  = qty * cur  * fxLive;
  if (!(openTL > 0) || Math.abs(curTL - openTL) < 0.005) return null;
  return { pct: ((curTL - openTL) / openTL) * 100, diff: curTL - openTL, openTL, curTL };
}

// USD/EUR mevduatta dünkü kapanış kuru bu kur seansı için kilitlenmeli mi? (döviz
// varlığındaki needsRefLock'un mevduat karşılığı; yalnız kur canlı seanstayken).
export function mevduatKurReferansiGerekli(asset, nowMs = Date.now()) {
  if (asset?.type !== 'Mevduat' || mevduatBirimi(asset) === 'TL') return false;
  const st = getAssetMarketStatus(asset, nowMs);
  if (st.kurSeans !== SESSION.LIVE) return false;
  return asset.refSessionDate !== st.kurSeansTarihi || !(parseFloat(asset.refFx) > 0);
}

// Tek günlük değişim hesabı — calcToday, kategori kartı, legend ve varlık satırı
// İSTİSNASIZ bunu çağırır. Başka hiçbir yerde ikinci bir formül yoktur.
//
// SÖZLEŞME K2.1/K2.2 (30 Tem 2026) — günlük değişim, kullanıcının REFERANS PARA
// BİRİMİNDEKİ gerçek servet değişimini gösterir; kur etkisi DAHİLDİR.
//
//   openTL = qty × open × refFx   (KİLİTLİ kur — K2.3: dünkü kapanışın karşılığı sabittir)
//   curTL  = qty × cur  × canlı kur (K2.1: bugünkü değer canlı kurla değerlenir)
//   pct    = (curTL − openTL) / openTL
//
// ESKİ DAVRANIŞ (30 Tem öncesi): her iki taraf da kilitli kurla değerleniyordu.
// Sonuç: portföyün TL toplamı kurla artıyor ama günlük değişim bunu göstermiyordu.
// 10 lot NVDA örneği (hisse +%2, dolar +%3): toplam 84.000 → 88.250 ₺ çıkıyor,
// rozet ise +1.680 ₺ diyordu — 2.570 ₺ ekranda açıklamasız kalıyordu.
// Ayrıca sistem kendi içinde tutarsızdı: gram altın kur etkisini zaten içeriyordu.
export function getDailyChange(asset, status) {
  if (asset?.type === 'Mevduat') return mevduatGunlukDegisim(asset, status);
  if (!canRenderDailyChange(asset, status)) return null;
  const open = parseFloat(asset.dayOpenNative);
  const cur  = parseFloat(asset.unitPriceNative);
  const qty  = getEffectiveQty(asset);
  if (!(qty > 0)) return null;

  const fxRef = parseFloat(asset.refFx) > 0 ? parseFloat(asset.refFx) : 1;

  // Canlı kur, katman 3'ün AYNI ANDA yazdığı iki alandan türetilir:
  // unitPrice (TL) ÷ unitPriceNative (native). Ayrı bir parametreye, yeni bir
  // alana veya ağ çağrısına gerek yoktur.
  // Yalnız refCurrency === 'USD' olan tiplerde uygulanır. TRY referanslı
  // tiplerde çarpan zaten 1'dir; türetme yapılırsa iki farklı yuvarlama
  // (roundTL vs roundNative) arasından mikro sapma girer ve bugün tam olarak
  // doğru çalışan hesaplar bozulur.
  let fxLive = fxRef;
  if (status.refCurrency === 'USD') {
    const tlNow  = parseFloat(asset.unitPrice);
    const natNow = parseFloat(asset.unitPriceNative);
    if (tlNow > 0 && natNow > 0) fxLive = tlNow / natNow;
  }

  const openTL = qty * open * fxRef;
  const curTL  = qty * cur  * fxLive;
  return {
    pct:    openTL > 0 ? ((curTL - openTL) / openTL) * 100 : 0,
    diff:   curTL - openTL,
    openTL,
    curTL,
  };
}

// Bir varlık kümesinin toplam günlük değişimi — politikadan geçmeyenler dışlanır.
export function aggregateDailyChange(assets, nowMs = Date.now()) {
  let openTotal = 0, curTotal = 0, count = 0;
  for (const a of assets || []) {
    const d = getDailyChange(a, getAssetMarketStatus(a, nowMs));
    if (!d) continue;
    openTotal += d.openTL;
    curTotal  += d.curTL;
    count++;
  }
  if (count === 0 || !(openTotal > 0)) return null;
  const diff = curTotal - openTotal;
  return { diff, pct: (diff / openTotal) * 100, openTotal, curTotal, count };
}

// ── K4.2.1 — KISMİ KAPSAM ────────────────────────────────────────────────
// Toplu günlük değişim, yalnız piyasası açık varlıklardan hesaplanır (K4.1).
// Bu fonksiyon "gösterilen yüzde portföyün TAMAMINI temsil ediyor mu?" sorusunu
// cevaplar; arayüz buna göre kapsamı belli eder (K4.2).
//
// Nakit ve miktarı sıfır olan varlıklar BİLİNÇLİ olarak dışarıdadır: ikisi de
// hiçbir koşulda günlük değişim üretmez. Paydaya katılırlarsa nakit tutan HER
// kullanıcı, tüm piyasalar açıkken bile sürekli "kısmi kapsam" görür — uyarı
// gürültüye dönüşür ve gerçekten kısmi olduğu anda fark edilmez (İ5).
//
// Ölçüt yalnız SEANS DURUMUDUR. Referansı henüz kilitlenmemiş bir varlık da
// hesaba giremez ama bu geçici bir durumdur ve "piyasa kapalı" demek değildir;
// kullanıcının yorumunu değiştirmeyeceği için kapsam işaretini tetiklemez.
export function hasPartialDailyScope(assets, nowMs = Date.now()) {
  for (const a of assets || []) {
    if (!a || a.type === 'Nakit' || a.type === 'Mevduat') continue;
    if (!(getEffectiveQty(a) > 0)) continue;
    const st = getAssetMarketStatus(a, nowMs);
    if (st.session !== SESSION.LIVE && st.session !== SESSION.AFTER_CLOSE) return true;
  }
  return false;
}

// ── AY BAŞI REFERANSI — TEK KANONİK KAYNAK ───────────────────────────────
// Sözleşme: İ3 (her değerin tek doğruluk kaynağı) · İ2 (bilmemek yanlış
// göstermekten iyidir) · K3.4 (referansın tarihi doğrulanır)
//
// SORUN: Ayın İLK gününde "ay başı referansı" ile "günlük referans" AYNI
// ekonomik gerçeği temsil eder — önceki seansın kapanışı. Buna rağmen iki ayrı
// yoldan üretiliyordu:
//   • dayOpenNative  → Yahoo meta.previousClose + K3.4 tarih doğrulaması
//   • monthOpen      → ayrı Yahoo çağrısı (interval=1d&range=2mo), bar dizisinden
//                      seçim, tarih doğrulaması YOK
// İkisi ayrışabilir ve ayrışma sessizdir: kullanıcı Portföy sekmesinde bir
// rakam, Nakit Akışı'nda başka bir rakam görür (31 Tem 2026'da sahada gözlendi).
//
// KANONİK KAYNAK: `dayOpenNative`. Gerekçesi — K3.4 tarih doğrulamasından
// geçiyor (17 Tem 2026 vakası bu korumayı doğurdu), seans kapılı (K3.3),
// diskte kalıcı ve ekrandaki en çok görülen rakam ondan besleniyor.
//
// FALLBACK YOK (bilinçli): Doğrulanmış referans yoksa ikinci ve daha zayıf bir
// kaynağa düşmek, çözdüğümüz İ3 ihlalini geri getirir. Bunun yerine `null`
// döner → o varlık hesaba girmez, uydurma sayı üretilmez.
//
// Ayın DİĞER günlerinde `dayOpenNative` farklı bir gerçeği temsil eder (dün),
// bu yüzden kanonik değildir; çağıran taraf `fetchMonthOpenPrice`'ı kullanır.
export function isFirstDayOfMonthTR(nowMs = Date.now()) {
  return new Date(nowMs + 3 * 3600000).getUTCDate() === 1;
}

// Dönüş: number  → kanonik ay başı referansı (native birimde)
//        null    → kanonik referans YOK; çağıran taraf ayın ilk gününde bu
//                  varlığı hesaba KATMAMALI (ikinci kaynağa düşmemeli)
export function getCanonicalMonthOpen(asset, status) {
  if (!asset || !status) return null;
  // K3.4 — referans bu seansa ait değilse doğrulanmamıştır.
  if (!asset.refSessionDate || asset.refSessionDate !== status.sessionDate) return null;
  const open = parseFloat(asset.dayOpenNative);
  if (!(open > 0) || !isFinite(open)) return null;
  return open;
}

// Kapalı piyasada yazılacak kapanışın TARİHİ kabul edilebilir mi?
//
// İki farklı doğrulama, çünkü iki farklı piyasa modeli var:
//   • Takvimi olan tipler (BIST/Fon/YHisse) → tarih, takvimden hesaplanan
//     ÖNCEKİ SEANSA birebir eşit olmalı. "En yakın güne düşme" yok.
//   • Takvimi olmayan tipler (Emtia/Döviz) → referansları TR 00:00 miladıdır,
//     karşılaştırılacak bir seans takvimi yoktur. Burada kural: tarih
//     gelecekte olmayacak ve 10 günden bayat olmayacak. Aynı 10 günlük sınır
//     `fetchMonthOpenPrice`ta da kullanılıyor (uzun bayram + hafta sonu ≈ 9 gün).
// Kripto 7/24 olduğu için hiç kapalı olmaz; bu yola girmez.
function kapanisTarihiKabul(asset, kapanisTarihi, status, nowMs) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(kapanisTarihi))) return false;

  const beklenen = sonTamamlananSeans(asset, nowMs);
  if (beklenen != null) return kapanisTarihi === beklenen;

  // Takvimsiz tipler
  const bugun = status?.trDate || getTRDateStr(nowMs);
  if (kapanisTarihi > bugun) return false;                       // gelecek tarih
  const [y, m, d] = kapanisTarihi.split('-').map(Number);
  const fark = (Date.UTC(...bugun.split('-').map((v, i) => i === 1 ? Number(v) - 1 : Number(v)))
                - Date.UTC(y, m - 1, d)) / DAY_MS;
  return fark >= 0 && fark <= 10;
}

// ── Fiyat uygulama — TEK YAZMA YOLU ───────────────────────────────────────
// Her varlık türü bu fonksiyondan geçer. Üç katman kesin olarak ayrıdır:
//
//   1) native fiyat    → canApplyNativePrice kapısına tabi (kapalıysa yazılmaz)
//   2) günlük referans → canLockDayOpen kapısına tabi (yalnız canlı seans)
//   3) TL çevrim       → KAPISIZ, her zaman canlı kurla
//
// Bu ayrım sayesinde "kapalı piyasada TL değer oynar ama günlük değişim oynamaz"
// tek yerde, tür ayrımı olmadan garanti altına alınır.
//
// Saf fonksiyondur — React'e bağımlı değildir, `nowMs` enjekte edilebilir.
export function applyPriceUpdate(asset, opts = {}) {
  // Döviz nakdi (1.7.5): aynı birimdeki Döviz varlığının yolundan geçer — kur
  // TL değerini yeniler, miktar (nakdin kendi tutarı) hiç değişmez. Tip ve ad
  // kullanıcınındır, geri yazılır. TL nakdi bu dala girmez.
  if (dovizNakitMi(asset)) return kimligiGeriAl(asset, applyPriceUpdate(fiyatKimligi(asset), opts));
  // Mevduat (1.7.5): değer piyasadan değil vade takviminden gelir (services/mevduat.js).
  // `mevduatKur` = USD/EUR mevduatta güncel kur (TL); TL mevduatta yok sayılır.
  if (asset?.type === 'Mevduat') {
    const yeni = mevduatFiyatla(asset, { kur: opts.mevduatKur ?? null, bugun: getTRParts(opts.nowMs ?? Date.now()).dateStr });
    // 9 Kas: USD/EUR mevduatta dünkü kapanış kuru, kurun seansına kilitli (günlük değişimde kur etkisi).
    const { mevduatOncekiKur = null, mevduatKurSeansTarihi = null } = opts;
    if (yeni !== asset && mevduatOncekiKur > 0 && isFinite(mevduatOncekiKur) && mevduatKurSeansTarihi) {
      return { ...yeni, refFx: String(mevduatOncekiKur), refSessionDate: mevduatKurSeansTarihi };
    }
    return yeni;
  }
  const { native = null, prevCloseNative = null, prevCloseSessionDate = null,
          oncekiKapanisNative = null, oncekiKapanisSessionDate = null,
          lockFx = null, liveFx = 1, nowMs = Date.now() } = opts;

  const status = getAssetMarketStatus(asset, nowMs);
  const refCur = status.refCurrency;
  const fxNow  = refCur === 'USD' ? liveFx : 1;
  // Örtük miktar ESKİ unitPrice/value'dan okunur — ikisi de aşağıda değişecek.
  const qty    = getEffectiveQty(asset);
  const tol    = maxPctFor(asset.type);
  const next   = { ...asset, refCurrency: refCur };

  // 1) NATIVE FİYAT
  // Bootstrap istisnası: varlığın hiç native fiyatı yoksa (yeni eklendi veya v4
  // migrasyonundan geçti) kapalı piyasada da ilk değer yazılır — aksi halde varlık
  // piyasa açılana kadar TL çevriminden de mahrum kalırdı.
  const isBootstrap = !(parseFloat(asset.unitPriceNative) > 0);

  // MAKULLÜK REFERANSI — eşik TEK SEANSLIK hareket için kalibre edilmiştir
  // (Fon %20, BIST %30, Kripto %60...). Depodaki fiyat GÜNLER öncesine ait
  // olabilir: kullanıcı uygulamayı 5 gün açmadıysa aradaki meşru birikimli
  // hareket eşiği aşabilir ve gerçek fiyat "bozuk veri" sanılıp reddedilir.
  // Bu, sessizce bayat fiyat + doğru referans bırakır — yani EKRANDA YANLIŞ
  // DEĞİŞİM. Ölçüldü: 5 gün kapalı senaryosunda fon −%13,64 gösteriyordu,
  // doğrusu +%4,55'ti.
  // Elimizde TARİHİ DOĞRULANMIŞ önceki seans kapanışı varsa karşılaştırma ONA
  // göre yapılır — eşiğin tanımladığı şey zaten "bir seansta bu kadar oynar mı".
  const tarihDogrulandi = prevCloseNative != null && prevCloseNative > 0 &&
                          prevCloseSessionDate &&
                          kapanisTarihiKabul(asset, prevCloseSessionDate, status, nowMs);
  const makulRef = tarihDogrulandi ? prevCloseNative : asset.unitPriceNative;

  // TAKVİMSİZ TİPLERDE GÜNÜN REFERANSI (21 Eki 2026, açılmayan portföy vakası).
  // Kripto/Emtia/Döviz'in önceki kapanışı TARİHSİZ gelir (TR 00:00 açılışı), o
  // yüzden yukarıdaki doğrulama hep depodaki fiyata düşer. Portföy aylarca
  // açılmadıysa birikmiş meşru hareket tek günlük eşiği aşar ve gerçek fiyat
  // reddedilir: ölçüldü, gram altın 3000→4200'de değer 30.000'de donuyor,
  // kriptoda 100→161'de ekranda −%37 hayali günlük değişim kalıyordu.
  // Çare: bugünün açılışı (kaynaktan ya da bu seans kilitlenmiş referans) ile
  // tek seanslık karşılaştırma İKİNCİ yol olarak denenir. Yalnız GENİŞLETİR:
  // eskiden kabul edilen hiçbir fiyat şimdi reddedilmez.
  // TAKVİMLİ TİPLERDE AYNI SORUN (16 Kas 2026, Orçun: aylarca açılmayan portföy):
  // BIST/Fon/ABD hissesinde kaynağın önceki kapanışı TAKVİMDEN beklenen önceki seansa
  // aitse (bugünün fiyatıyla tek seans arayla), birikmiş hareket ne olursa olsun
  // makullük ona göre yapılır. Seans kapandıktan sonra `kapanisTarihiKabul` bugünün
  // kapanışını beklediği için bu yol orada da gerekir. Yalnız genişletir.
  const oncekiSeans = TAKVIMSIZ_TIPLER.has(asset.type) ? null : getPreviousSessionDate(asset, nowMs);
  const gunReferansi = !TAKVIMSIZ_TIPLER.has(asset.type)
    ? ((prevCloseNative != null && prevCloseNative > 0 && oncekiSeans != null &&
        prevCloseSessionDate === oncekiSeans) ? prevCloseNative : null)
    : (prevCloseNative != null && prevCloseNative > 0 && prevCloseSessionDate == null) ? prevCloseNative
    : (asset.refSessionDate === status.sessionDate && parseFloat(asset.dayOpenNative) > 0) ? asset.dayOpenNative
    : null;

  let nativeYazildi = false;
  if (native != null && native > 0 && (isBootstrap || canApplyNativePrice(asset, status))) {
    if (isPlausiblePrice(native, makulRef, tol) ||
        (gunReferansi != null && isPlausiblePrice(native, gunReferansi, tol))) {
      next.unitPriceNative = String(roundNative(native, asset.type));
      nativeYazildi = true;
    }
  }

  // 1b) KAPALI PİYASADA CARİ FİYAT — TARİHİ DOĞRULANMIŞ SON SEANS KAPANIŞI
  //
  // SORUN (ölçüldü, 4 Eyl 2026): piyasa kapalıyken hiçbir native fiyat
  // yazılmadığı için cari fiyat, uygulamanın EN SON AÇILDIĞI ana çakılıyordu.
  // Salı 14:00'te açıp Cumartesi açan kullanıcı, Salı'nın GÜN İÇİ fiyatını
  // cari fiyat olarak görüyordu; portföy değeri buna göre hesaplanıyordu
  // (10 lot × 100 = 1.000 ₺, gerçek Cuma kapanışıyla 1.080 ₺ olmalıydı).
  // Günlük değişim gizlendiği için yanlış YÜZDE gösterilmiyordu — hata
  // doğrudan DEĞERDEYDİ. "Piyasa kapalı" ile "uygulama kapalı" karışıyordu.
  //
  // ÇÖZÜM, `canApplyNativePrice` KAPISINI DEĞİŞTİRMEZ. O kapı "kapalı piyasada
  // AKAN veriye güvenilmez" diyor ve bu doğru olmaya devam ediyor. Burada
  // yazılan şey akan veri değil, TARİHİ DOĞRULANMIŞ son seans kapanışıdır —
  // farklı sağlayış, farklı güven düzeyi. `prevCloseSessionDate` VERİLMEMİŞSE
  // bu yol hiç çalışmaz; yani eski çağrı biçimlerinin davranışı birebir aynı
  // kalır (kabul testlerindeki hafta sonu senaryoları dahil).
  // `tarihDogrulandi` yukarıda BİR KEZ hesaplandı; hem makullük referansı hem
  // bu yol AYNI kararı kullanır — ikisi ayrışamaz.
  if (!nativeYazildi && !isBootstrap && tarihDogrulandi &&
      (status.session === SESSION.CLOSED || status.session === SESSION.PRE_OPEN)) {
    // Uzun aradan sonra (16 Kas 2026): depodaki fiyat aylar öncesine ait olabilir;
    // son kapanış, tarihi doğrulanmış BİR ÖNCEKİ seans kapanışıyla da kıyaslanır
    // (tek seanslık hareket). Yalnız genişletir.
    const oncekiDogru = oncekiKapanisNative != null && oncekiKapanisNative > 0 &&
      oncekiKapanisSessionDate != null &&
      oncekiKapanisSessionDate === oncekiIslemGunu(asset.type, String(prevCloseSessionDate)) &&
      isPlausiblePrice(prevCloseNative, oncekiKapanisNative, tol);
    if (isPlausiblePrice(prevCloseNative, asset.unitPriceNative, tol) || oncekiDogru) {
      next.unitPriceNative = String(roundNative(prevCloseNative, asset.type));
      // Bu kapanışı YAZDIĞIMIZI işaretle. Hafta sonu boyunca aynı kapanış barı
      // ikinci kez yazılmasın: emtia serisi TL'ye CANLI kurla/CANLI spot oranıyla
      // çevrildiği için aynı bar her gün FARKLI bir TL üretiyor (13 Eyl 2026
      // saha vakası). `refSessionDate` tek başına yetmiyor — uygulama o seansı
      // hiç canlı görmediyse boş kalıyor. Bkz. kapanisTazelemeGerekli.
      next.kapanisSeansDate = String(prevCloseSessionDate);
      // Yazım anı (29 Kas 2026): kapanış kesinleşmeden alındıysa kilit tutmaz, bir kez daha
      // yazılır (kapanisTazelemeGerekli). Yalnız takvimsiz tipler; diğerlerinde alan yazılmaz.
      if (TAKVIMSIZ_TIPLER.has(asset.type)) next.kapanisYazimAni = nowMs;
      // ABD önceki seans değişimi için kapanıştan BİR ÖNCEKİ seansın kapanışı
      // (getOncekiSeansDegisimi). Tarihi takvimden doğrulanır; tutmazsa alan
      // silinir — eski seansın değeri yeni kapanışla eşleşip yanlış yüzde üretmesin.
      // 16 Kas: BIST ve Fon da (Orçun: gece ve hafta sonu son seansın değişimi).
      // 17 Kas: Emtia ve Döviz de (Orçun: "Tümü. İstisnasız … emtialara kadar tamamı").
      if (ONCEKI_SEANS_TIPLERI.has(asset.type)) {
        if (oncekiDogru) next.kapanisOncekiNative = String(roundNative(oncekiKapanisNative, asset.type));
        else delete next.kapanisOncekiNative;
      }
    }
  }

  // 2) GÜNLÜK REFERANS — seans başına bir kez, yalnız canlı seansta.
  // Referans "seans açılışındaki ilk fiyat" DEĞİL, önceki düzenli seans kapanışıdır.
  // İSTİSNA — "eklendiği an" kuralı: varlık BU seansta sıfırdan eklendiyse
  // (bornSessionDate === bu seans), günlük değişim referansı = eklendiği an fiyatı
  // (yani ŞU ANKİ ilk fiyat), önceki kapanış DEĞİL. O gün kullanıcı %0'dan başlar,
  // sadece kendi elde tuttuğu süredeki hareketi görür. Ertesi seans normale döner.
  const curNative = parseFloat(next.unitPriceNative) || 0;
  const bornToday = asset.bornSessionDate && asset.bornSessionDate === status.sessionDate;

  if (curNative > 0 && bornToday && !(parseFloat(asset.dayOpenNative) > 0)) {
    // Bugün doğdu ve henüz referans kilitlenmedi → referans = şu anki fiyat (eklendiği an).
    next.dayOpenNative  = String(roundNative(curNative, asset.type));
    next.refSessionDate = status.sessionDate;
    next.refFx          = String(lockFx != null && lockFx > 0 ? lockFx : fxNow);
  } else if (curNative > 0 && (canLockDayOpen(asset, status) || canLockDayOpenAfterClose(asset, status))) {
    const gecKilit = !canLockDayOpen(asset, status);
    const needLock = asset.refSessionDate !== status.sessionDate ||
                     !(parseFloat(asset.dayOpenNative) > 0);

    if (needLock) {
      // ── REFERANSIN TARİHİ DOĞRULANIR ─────────────────────────────────
      // Takvimden hesaplanan beklenen gün ile kaynağın verdiği barın günü
      // eşleşmiyorsa o veri KULLANILMAZ. Bu, "bar eksikse sessizce daha eskiye
      // düş" davranışını kökten kapatır (17 Tem 2026 vakası).
      const expectedPrev = getPreviousSessionDate(asset, nowMs);
      let refValue = null;

      // Kaynak (a): veri sağlayıcının önceki kapanışı — tarihi tutuyorsa
      // Geç kilitte (seans kapandıktan sonra) takvimli tiplerde kaynağın tarihi ŞART:
      // tarihsiz bir "önceki kapanış" kapanış sonrası bugünün kapanışı olabilir.
      const sourceDateOk = expectedPrev == null ||
                           (prevCloseSessionDate == null ? !gecKilit : prevCloseSessionDate === expectedPrev);
      if (prevCloseNative != null && prevCloseNative > 0 && sourceDateOk) {
        refValue = prevCloseNative;
      }

      // Kaynak (b): KENDİ KAYDIMIZ. Önceki seansta uygulama çalıştıysa o seansın
      // son fiyatı `unitPriceNative`de duruyordur.
      // ⚠️ 8 Eki 2026 (ASELSAN −%4,52 vakası): GÜN İÇİNDE işlem gören varlıkta
      // (BIST, ABD hissesi) "son görülen fiyat" kapanış DEĞİLDİR — kullanıcı
      // dün öğlen baktıysa öğlen fiyatıdır; değişim zehirlenir. Bu yüzden orada
      // kendi kaydımız YALNIZ o seansın doğrulanmış kapanışıysa kullanılır
      // (`kapanisSeansDate` — 1b yolu yazar). Günde tek fiyatı olan varlıkta
      // (Fon) son görülen fiyat zaten o günün fiyatıdır; davranış aynı.
      const gunIci = asset.type === 'BIST' || asset.type === 'YHisse';
      const kayitKapanis = !gunIci || asset.kapanisSeansDate === expectedPrev;
      if (refValue == null && expectedPrev != null && kayitKapanis &&
          asset.refSessionDate === expectedPrev &&
          parseFloat(asset.unitPriceNative) > 0) {
        refValue = parseFloat(asset.unitPriceNative);
      }

      // Hiçbiri yoksa: kilitleme. Değişim gizli kalır — yanlış göstermekten iyidir.
      if (refValue != null && isPlausiblePrice(refValue, curNative, tol)) {
        next.dayOpenNative  = String(roundNative(refValue, asset.type));
        next.refSessionDate = status.sessionDate;
        // Kur, referansla BİRLİKTE kilitlenir → kapanış sonrası günlük TL tutar oynamaz.
        next.refFx          = String(lockFx != null && lockFx > 0 ? lockFx : fxNow);
      }
    }
  }

  // 3) TL ÇEVRİM — kapı yok. Portföyün TL değeri kapalı piyasada da kurla oynar.
  if (curNative > 0) {
    next.unitPrice = String(roundTL(asset.type, curNative * fxNow));
    if (qty > 0) next.value = String(Math.round(qty * curNative * fxNow));
  }
  return next;
}

// ── KAPALI PİYASA TAZELEMESİ İDEMPOTENT Mİ? ───────────────────────────────
// "Elimizdeki fiyat zaten bu kapanış seansına aitse, onu YENİDEN YAZMA."
//
// SAHA VAKASI (13 Eyl 2026, Orçun'un yedeğinden ölçüldü): hafta sonu portföy
// toplamı iki kez oynadı — 11 Eyl 5.631.489 → 12 Eyl 5.623.176 → 13 Eyl
// 5.630.495. Hareketin TAMAMI dört emtia varlığından geldi; üç altın varlığı
// birebir aynı oranda oynadı (−%1,1006 / −1,1007 / −1,1003), yani tek ortak
// çarpan vardı: gram altın fiyatı.
//
// KÖK NEDEN: `fetchPriceSeries` emtia serisini TL'ye çevirirken CANLI `k`
// (spot/vadeli) ve CANLI kur uyguluyor. Hafta sonu vadeli donmuş olduğu için
//     vadeli_cuma × (spot_canlı / vadeli_cuma) = spot_canlı
// sadeleşiyor ve fiyat fiilen `spot_canlı × kur / 31,1035` oluyor. Kuruşu
// kuruşuna doğrulandı: 6790,17 hesap = 6790,17 kayıtlı.
// Sonuç: AYNI Cuma barı, hafta sonunun her günü FARKLI bir TL değeri üretiyor.
// Kod bunu "tarihi doğrulanmış son seans kapanışı" sanıp yazıyordu.
//
// Eski tetikleyici TAKVİM GÜNÜNE bakıyordu (`kapaliTazelemeRef !== trBugun`),
// bu yüzden Cumartesi ve Pazar ayrı ayrı yazıyordu. Artık kapanışın SEANSINA
// bakılıyor. İKİ işaretçi birlikte "elimizdeki fiyat bu seansa ait mi" sorusunu
// cevaplıyor:
//
//   refSessionDate     → uygulamanın varlığı en son CANLI gördüğü seans
//                        (`canLockDayOpen` yalnız canlı seansta yazar)
//   kapanisSeansDate   → daha önce YAZDIĞIMIZ kapanış barının seansı
//
// Herhangi biri kapanış seansına eşitse → YAZMA. İkisi de eskiyse → YAZ.
//
// Neden ikisi de gerekli:
//   · Yalnız refSessionDate: uygulama Cuma seansını hiç görmediyse boş/eski
//     kalır; Cumartesi yazar, Pazar YİNE yazar → sürüklenme geri gelir.
//   · Yalnız kapanisSeansDate: Cuma canlı açılmış bir varlıkta hiç yazım
//     olmadığı için boştur; Cumartesi gereksiz bir yazım yapılır ve o yazım
//     zaten kirlenmiş TL değerini getirir.
//
// Böylece 4 Eylül düzeltmesi ("piyasa kapalı ≠ uygulama kapalı") KORUNUR:
// Salı'da kalmış bir varlığa Cuma kapanışı yine BİR KEZ yazılır.
//
// ⚠️ `canApplyNativePrice` kapısına DOKUNULMADI. Bu fonksiyon o kapıdan
//    geçmiş bir yazımın GEREKLİ olup olmadığını söyler, izinli olup olmadığını
//    değil. Bekçi: test/unit/haftaSonuEmtiaSuruklenmesi.test.mjs
export function kapanisTazelemeGerekli(asset, kapanisSessionDate) {
  if (!asset) return false;
  if (dovizNakitMi(asset)) asset = fiyatKimligi(asset); // döviz nakdi = Döviz (17 Kas)
  // Tarihsiz kapanış politika tarafından zaten reddedilir; burada da istemeyiz.
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(kapanisSessionDate || ''))) return false;
  if (asset.refSessionDate   === kapanisSessionDate && !TAKVIMSIZ_TIPLER.has(asset.type)) return false;
  if (asset.kapanisSeansDate === kapanisSessionDate) {
    // KESİNLEŞME EMNİYETİ (29 Kas 2026): kapanış barı seans bitmeden/kesinleşmeden alındıysa
    // (`kapanisYazimAni` kesinleşme anından önce) aynı seans bir kez daha yazılır. Kesinleşmiş
    // değer yazıldıktan sonra kilit yine tutar → 13 Eyl hafta sonu sürüklenmesi geri gelmez.
    const yazim = Number(asset.kapanisYazimAni);
    const kesin = TAKVIMSIZ_TIPLER.has(asset.type) ? kapanisKesinlesmeAni(asset.type, kapanisSessionDate) : null;
    if (!(yazim > 0) || kesin == null || yazim >= kesin) return false;
  }
  // ── GERİYE YAZMA YOK ──────────────────────────────────────────────────
  // Kapanış barı, varlığı en son CANLI gördüğümüz seanstan ESKİYSE elimizdeki
  // bilgi daha iyidir; onu bozmayız. Ölçülen vaka: Yahoo `USDTRY=X` için Cuma
  // barı yayınlamıyor, yerine CUMARTESİ barı veriyor (13 Eyl 2026'da doğrulandı;
  // CHFTRY/GBPTRY'de Cuma barı VAR). Bu yüzden Cumartesi "bugünden önceki son
  // bar" PERŞEMBE'ye düşüyor ve Cuma fiyatının üstüne Perşembe kapanışı
  // yazılıyordu. ISO tarih olduğu için dize karşılaştırması kronolojik.
  //
  // Bu kural yalnız yazımı ENGELLER, asla yeni yazım açmaz — dolayısıyla yeni
  // bir hareket üretemez. 4 Eylül düzeltmesi etkilenmez: orada kapanış
  // (Cuma) referanstan (Salı) YENİdir, koşula hiç girmez.
  if (asset.refSessionDate && kapanisSessionDate < asset.refSessionDate) return false;
  return true;
}

// Bu varlık için bu seansta referans kilidi gerekiyor mu?
// (gereksiz ağ isteği atmamak için — kilit gerekmiyorsa openPrice çağrısı yapılmaz)
export function needsRefLock(asset, nowMs = Date.now()) {
  const st = getAssetMarketStatus(asset, nowMs);
  if (!canLockDayOpen(asset, st) && !canLockDayOpenAfterClose(asset, st)) return false;
  return asset.refSessionDate !== st.sessionDate || !(parseFloat(asset.dayOpenNative) > 0);
}

// Native fiyat hassasiyeti — USD hisse ve TL fiyatlar için ortak.
// Kripto istisnası (21 Eki 2026): 4 ondalık, 1 TL altı paraları bozuyordu —
// PEPE (≈0,000226 TL) 0,0002'ye inip değeri %11 sapıyor, BTTC (≈0,0000193 TL)
// 0'a inip hiç fiyatlanamıyordu. Kriptoda 1'in altı 6 anlamlı haneyle tutulur.
function roundNative(v, type) {
  if (type === 'Kripto' && Math.abs(v) < 1) return Number(v.toPrecision(6));
  return Math.round(v * 10000) / 10000;
}

// TL yuvarlama — tür bazında mevcut davranış korunur.
function roundTL(type, v) {
  // Kripto: 100 TL ve üstü kuruş (2 hane), altında 6 anlamlı hane — services/prices.js
  // usdTLYuvarla ile AYNI kural. Tam TL'ye yuvarlama, altında 0,5 TL altı paraları
  // (VET, ONE, PEPE…) "0" yazıyordu (21 Eki 2026); üstünde ise 150,40'ı "150" yapıp
  // detaydaki K/Z'yi −%0,27 sapıtıyordu (H-1b, 20 Kas 2026). Değer (qty × fiyat) ayrı yuvarlanır.
  if (type === 'Kripto') return Math.abs(v) >= 100 ? Math.round(v * 100) / 100 : Number(v.toPrecision(6));
  if (type === 'Fon')    return Math.round(v * 1000) / 1000;
  if (type === 'Doviz')  return v;
  return Math.round(v * 100) / 100;
}

// ── Beklenen referans günü ────────────────────────────────────────────────
// "Bu varlık için günlük referans HANGİ güne ait olmalı?" sorusunun cevabı.
// Takvimden hesaplanır — veri kaynağına sorulmaz.
//
// Bu fonksiyon 17 Tem 2026'daki hatanın panzehiridir: Yahoo 15-16 Temmuz'un
// günlük barlarını NULL döndürüyordu, prices.js "bugünden önceki ilk geçerli bar"
// diye 14 Temmuz'a düşüyor ve onu "dünkü kapanış" sanıyordu. Sonuç: iki günlük
// hareket tek günlük değişim gibi görünüyordu (DSTKF -%18,96 yerine -%9,99).
// Kod hangi güne düştüğünü hiç sormuyordu. Artık soruyor.
//
// Yalnızca "önceki seans kapanışı" mantığıyla çalışan türler için anlamlıdır.
// Emtia/Döviz/Kripto'da referans TR 00:00 miladıdır → null döner, doğrulama atlanır.
export function getPreviousSessionDate(asset, nowMs = Date.now()) {
  const type = asset?.type;
  if (type !== 'BIST' && type !== 'Fon' && type !== 'YHisse') return null;

  const status = getAssetMarketStatus(asset, nowMs);
  if (!status.sessionDate) return null;
  return oncekiIslemGunu(type, status.sessionDate);
}

// Verilen günden ÖNCEKİ ilk işlem günü (takvimden). Takvim bilinmiyorsa null.
export function oncekiIslemGunu(type, gun) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(gun || ''))) return null;
  const isBist  = (type === 'BIST' || type === 'Fon');
  const holMap  = isBist ? BIST_HOLIDAYS : US_EQUITY_HOLIDAYS;

  const [y, m, d] = gun.split('-').map(Number);
  let cur = Date.UTC(y, m - 1, d);

  // Geriye doğru ilk işlem gününü bul. 15 gün, en uzun bayram + hafta sonu için yeterli.
  for (let i = 0; i < 15; i++) {
    cur -= DAY_MS;
    const dt  = new Date(cur);
    const dow = dt.getUTCDay();
    if (dow === 0 || dow === 6) continue;
    const yy = dt.getUTCFullYear();
    const ds = `${yy}-${String(dt.getUTCMonth() + 1).padStart(2, '0')}-${String(dt.getUTCDate()).padStart(2, '0')}`;
    const hol = holidayLookup(holMap, yy, ds);
    if (hol === null) return null;  // takvim bilinmiyor → doğrulayamayız, uydurmayalım
    if (hol === true) continue;     // tatil → bir gün daha geriye
    return ds;                      // önceki işlem günü
  }
  return null;
}

// ── Son TAMAMLANAN seans ─────────────────────────────────────────────────
// "Piyasa şu an kapalıysa ekrandaki fiyat HANGİ seansın kapanışı olmalı?"
// Çoğu durumda bu, `getPreviousSessionDate`'tir. Tek istisna ABD hissesinde
// kapanıştan sonraki TR gecesidir: 16:00 ET'den sonra TR günü değiştiyse
// durum PRE_OPEN'dır ama sessionDate'in (bugünün ET günü) seansı az önce
// TAMAMLANMIŞTIR — beklenen kapanış dünün değil, bugünün kapanışıdır.
// Pencere yalnız YAZ saatinde vardır: TR 00:00–07:00 (16:00 EDT = 23:00 TR).
// Kışın 16:00 EST = 00:00 TR olduğundan kapanış anının TR günü bugünle aynı
// kalır ve akşam boyunca AFTER_CLOSE sürer (ET gece yarısına, 08:00 TR'ye dek).
// Eskiden bu pencerede dünkü kapanış "doğrulanmış" sayılıp bugünün gerçek
// kapanışının üstüne yazılıyordu (11 Kas 2026, ABD önceki seans işi).
export function sonTamamlananSeans(asset, nowMs = Date.now()) {
  if (asset?.type === 'YHisse') {
    const st = getAssetMarketStatus(asset, nowMs);
    if (st.session === SESSION.PRE_OPEN && getETParts(nowMs).min >= 960) return st.sessionDate;
  }
  return getPreviousSessionDate(asset, nowMs);
}

// ── ABD hissesinde ÖNCEKİ SEANSIN DEĞİŞİMİ (Orçun, 11 Kas 2026) ──────────
// "Bir önceki günün değişimini o kullandığımız sarı kırmızının biraz soluk
// haliyle koyabiliriz … piyasa açılana kadar öyle kalır. Piyasa açıldıktan
// sonra normal rengine geri döner."
//
// Yalnız satır içindir; toplam rozete (aggregateDailyChange) KATILMAZ —
// rozet "bugün"ü anlatır, bu ise kapanmış bir seansı.
// Gösterilir ancak:
//   · piyasa PRE_OPEN ya da CLOSED,
//   · ekrandaki fiyat son tamamlanan seansın TARİHİ DOĞRULANMIŞ kapanışı
//     (`kapanisSeansDate` — 1b yolu yazar; gün içi son görülen fiyat DEĞİL),
//   · o seanstan bir önceki seansın kapanışı da aynı yazımla gelmiş
//     (`kapanisOncekiNative`).
// Biri eksikse null — yanlış göstermektense hiç göstermemek.
// Değişim USD (native) fiyattan; TL tutarı bugünkü değer üzerinden.
//
// GENİŞLETME (Orçun, 16 Kas 2026: "gece ve hafta sonu da son seansın günlük değişimi
// soluk renkte; varlık, kategori, alt kategori ve toplamda"): BIST ve Fon da girer;
// toplam/kategori artık `aggregateGunlukDegisim` ile bunu da katar (soluk işaretiyle).
// Önceki kapanış iki kaynaktan biri: (a) 1b yolunun yazdığı tarihli
// `kapanisOncekiNative`, (b) yoksa o seansta kilitlenmiş kendi referansımız
// (`refSessionDate === son` → `dayOpenNative` zaten son seanstan önceki kapanıştır).
// TAKVİMSİZ TİPLER (Emtia, Döviz — 17 Kas 2026): yalnız hafta sonu kapanır, seans takvimi
// yok. Son kapanış, bugünden önceki son hafta içi gününden eski olmamalı (USDTRY Yahoo'da
// Cumartesi barı verir — o da kabul). Önceki kapanış YALNIZ seriden (tarihi doğrulanmış);
// TR 00:00 referansı kapanış değildir, yedek olarak kullanılmaz.
// Piyasa ŞU AN canlı mı (18 Kas 2026, TestFlight 158: ABD hissesi TSİ 07:15'te — NY 23:15,
// seans kapalı — parlak görünüyordu). Kapanış sonrası (AFTER_CLOSE) günün değişimi hâlâ
// hesaplanır ama piyasa KAPALIDIR → soluk. Yalnız LIVE parlak.
function canliSeansta(a, nowMs) {
  return getAssetMarketStatus(a, nowMs).session === SESSION.LIVE;
}
// BUGÜN KAPANDI mı (Orçun, 19 Kas 2026, Android 1.7.7 canlıda: "toplam portföyün günlük
// değişimi borsa İstanbul kapanınca hesaptan düştü. Bu doğru bir davranış değil. Gece
// yarısına kadar (00:00) o gün içindeki tüm varlıkların değişimi hesaba katılmalıydı.").
// Seansı BUGÜN (TR takvim günü) biten piyasa, TR 00:00'a kadar günün değişimini toplama
// taşır. ABD'nin sessionDate'i ET günüdür: kışın 16:00 ET = 00:00 TR olduğundan TR gece
// yarısından sonraki AFTER_CLOSE (ET günü dün) buraya girmez — 00:00'da yeni gün başlar.
function bugunKapandi(a, nowMs) {
  const st = getAssetMarketStatus(a, nowMs);
  return st.session === SESSION.AFTER_CLOSE && st.sessionDate === getTRDateStr(nowMs);
}
// Piyasası olmayan kayıt: TL nakit ve mevduat. Döviz nakdi piyasalıdır (kur).
function piyasasiz(a) {
  return !a || a.type === 'Mevduat' || (a.type === 'Nakit' && !dovizNakitMi(a));
}
function sonHaftaIciOncesi(nowMs) {
  const bugun = getTRDateStr(nowMs);
  const [y, m, d] = bugun.split('-').map(Number);
  let cur = Date.UTC(y, m - 1, d);
  for (let i = 0; i < 7; i++) {
    cur -= DAY_MS;
    const dow = new Date(cur).getUTCDay();
    if (dow !== 0 && dow !== 6) return new Date(cur).toISOString().slice(0, 10);
  }
  return null;
}
const ONCEKI_SEANS_TIPLERI = new Set(['YHisse', 'BIST', 'Fon', 'Emtia', 'Doviz']);
export function getOncekiSeansDegisimi(asset, nowMs = Date.now()) {
  // Döviz nakdi (USD/EUR nakit) kurun son seansını taşır (Orçun, 17 Kas: "döviz ekleyenlerde
  // kur değişiminden kaynaklı günlük değişim gösterilsin … soluk ve parlak").
  if (asset && dovizNakitMi(asset)) asset = { ...fiyatKimligi(asset), value: asset.value };
  if (!ONCEKI_SEANS_TIPLERI.has(asset?.type)) return null;
  const st = getAssetMarketStatus(asset, nowMs);
  if (st.session !== SESSION.PRE_OPEN && st.session !== SESSION.CLOSED) return null;
  // KAPALI DÖNEMDE EKLENEN VARLIK (19 Kas 2026, yüksek çabalı test KALAN d): hafta sonu ya
  // da gece eklenen fon/emtia/döviz/hisse, eklendiği an referansını bu kapalı döneme kilitler
  // (applyPriceUpdate "eklendiği an"), bu yüzden son seansın kapanışı ona hiç yazılmaz
  // (kapanisTazelemeGerekli geriye yazmaz) → satır BOŞ kalıyordu. Kural: değişim 0 (soluk).
  if (asset.bornSessionDate && String(asset.bornSessionDate) === st.sessionDate) {
    const q0 = getEffectiveQty(asset), v0 = parseFloat(asset.value) || 0, c0 = parseFloat(asset.unitPriceNative);
    if (!(q0 > 0) || !(v0 > 0) || !(c0 > 0)) return null;
    const son0 = TAKVIMSIZ_TIPLER.has(asset.type) ? (asset.kapanisSeansDate || null) : sonTamamlananSeans(asset, nowMs);
    return { pct: 0, diff: 0, seans: son0, curTL: v0, openTL: v0 };
  }
  const takvimsiz = TAKVIMSIZ_TIPLER.has(asset.type);
  const son = takvimsiz ? asset.kapanisSeansDate : sonTamamlananSeans(asset, nowMs);
  if (!son || asset.kapanisSeansDate !== son) return null;
  if (takvimsiz) {
    const alt = sonHaftaIciOncesi(nowMs);
    if (!alt || son < alt || son >= getTRDateStr(nowMs)) return null;
  }
  // SONRADAN EKLENEN VARLIK (Orçun, 19 Kas 2026, simülatör turu: "varlık eklendiği andaki
  // fiyat baz alınarak değişim o fiyattan hemen hesaplanmaya başlamalı"): kullanıcı son
  // seansın hareketini yaşamadıysa o hareket ona yazılmaz.
  //   · Son seanstan SONRA eklendiyse (kapalı piyasada, gece, hafta sonu) → değişim 0
  //     (soluk). Toplama 0 olarak katılır; "+15 → +29 → −31 ₺" sıçraması biter.
  //   · Son seansın İÇİNDE eklendiyse → referans eklendiği anın fiyatı (applyPriceUpdate'in
  //     "eklendiği an" kuralı `dayOpenNative`'e yazar), önceki kapanış DEĞİL.
  // `bornSessionDate` yoksa (eski kayıt) davranış aynen kalır.
  const dogum  = asset.bornSessionDate ? String(asset.bornSessionDate) : null;
  const cur    = parseFloat(asset.unitPriceNative);
  if (dogum && dogum > son) {
    const qty0 = getEffectiveQty(asset);
    const deger0 = parseFloat(asset.value) || 0;
    if (!(qty0 > 0) || !(deger0 > 0) || !(cur > 0)) return null;
    return { pct: 0, diff: 0, seans: son, curTL: deger0, openTL: deger0 };
  }
  let onceki = parseFloat(asset.kapanisOncekiNative);
  if (dogum && dogum === son && asset.refSessionDate === son && parseFloat(asset.dayOpenNative) > 0) {
    onceki = parseFloat(asset.dayOpenNative);
  } else if (!takvimsiz && !(onceki > 0) && asset.refSessionDate === son) onceki = parseFloat(asset.dayOpenNative);
  if (!(onceki > 0) || !isFinite(onceki) || !(cur > 0) || !isFinite(cur)) return null;
  const qty = getEffectiveQty(asset);
  if (!(qty > 0)) return null;
  const pct   = ((cur - onceki) / onceki) * 100;
  const deger = parseFloat(asset.value) || 0;
  const diff  = deger * (1 - onceki / cur);
  return { pct, diff, seans: son, curTL: deger, openTL: deger - diff };
}

// Varlık / kategori / toplam için TEK günlük değişim toplamı (16 Kas 2026).
// Her varlık: canlı günlük değişim (getDailyChange) varsa o, yoksa piyasası kapalıysa
// son seansın değişimi (getOncekiSeansDegisimi). `soluk`: toplama EN AZ BİR kapanmış
// seans değişimi katıldıysa — arayüz soluk renkte ve "SON SEANS" etiketiyle gösterir.
// (Önizlemede yakalandı: hafta sonu kripto canlıyken toplam, Cuma'nın hisse değişimini
// bugünün kripto değişimiyle tam renkte karıştırıp "son seans" olduğunu söylemiyordu.) `eksik`: değişimi
// gösterilemeyen (nakit/mevduat dışı, miktarlı) varlık sayısı — kapsam işareti için.
export function aggregateGunlukDegisim(assets, nowMs = Date.now()) {
  let openTotal = 0, curTotal = 0, count = 0, canliSayi = 0, eksik = 0;
  for (const a of assets || []) {
    const canli = getDailyChange(a, getAssetMarketStatus(a, nowMs));
    const d = canli || getOncekiSeansDegisimi(a, nowMs);
    if (!d || !(d.openTL > 0)) {
      if (!piyasasiz(a) && getEffectiveQty(a) > 0) eksik++;
      continue;
    }
    openTotal += d.openTL;
    curTotal  += d.curTL;
    count++;
    if (canli) canliSayi++;
  }
  if (count === 0 || !(openTotal > 0)) return null;
  const diff = curTotal - openTotal;
  return { diff, pct: (diff / openTotal) * 100, openTotal, curTotal, count, soluk: canliSayi < count, eksik };
}

// ── SOLUK ROZETİN SEANS ARALIĞI (S2, Tuna 29 Kas 2026) ──────────────────
// Soluk rozet (aggregateGunlukDegisim) her varlığın SON SEANSININ değişimini toplar. Grafik
// bu tutarı "dün → bugün" aralığına değil, son seansın aralığına hizalar
// (portfolioHistory.js sonGunuHizala, S2). Bu fonksiyon o aralığı verir:
//   son : katkı veren varlıkların en geç seans günü (grafikte "son seans günü"),
//   alt : o günden önceki seans günlerinin en erkeni (BIST/Fon ve ABD kendi takviminden,
//         Emtia/Döviz yalnız hafta sonu kapalı → önceki hafta içi günü).
// Toplamla AYNI katkı kuralı: canlı değişim varsa o (seans = durumun seans günü), yoksa
// getOncekiSeansDegisimi (seans = döndürdüğü gün). Piyasasız kayıt (TL nakit, mevduat)
// seans belirlemez. Katkı yoksa null.
function oncekiHaftaIci(gun) {
  const [y, m, d] = String(gun).split('-').map(Number);
  let cur = Date.UTC(y, m - 1, d);
  for (let i = 0; i < 7; i++) {
    cur -= DAY_MS;
    const dow = new Date(cur).getUTCDay();
    if (dow !== 0 && dow !== 6) return new Date(cur).toISOString().slice(0, 10);
  }
  return null;
}
export function solukSeansAraligi(assets, nowMs = Date.now()) {
  let son = null, alt = null;
  for (const a of assets || []) {
    if (piyasasiz(a) || !(getEffectiveQty(a) > 0)) continue;
    const st = getAssetMarketStatus(a, nowMs);
    const canli = getDailyChange(a, st);
    const seans = canli ? st.sessionDate : getOncekiSeansDegisimi(a, nowMs)?.seans;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(String(seans || ''))) continue;
    const tip = dovizNakitMi(a) ? 'Doviz' : a.type;
    const onceki = (tip === 'BIST' || tip === 'Fon' || tip === 'YHisse')
      ? (oncekiIslemGunu(tip, seans) || oncekiHaftaIci(seans))
      : oncekiHaftaIci(seans);
    if (!son || seans > son) son = seans;
    if (onceki && (!alt || onceki < alt)) alt = onceki;
  }
  return son ? { son, alt } : null;
}

// ── GÜNLÜK DEĞİŞİM KİPİ — PORTFÖY DÜZEYİNDE TEK KURAL (Orçun, 17 Kas 2026) ──
// "Eğer bütün piyasalar kapalıysa … son seans yazsın … açık soluk renkte günlük
// değişimi gösterelim. … Ama portföyde herhangi bir varlık o anda canlı fiyat
// veriyorsa o zaman bu işlere hiç girmeyelim. O günlük değişimi sadece o … açık
// kategoriden yapalım. … Diğerlerini hiç göstermesin."
//   'canli'    → portföyde EN AZ BİR varlık canlı günlük değişim veriyor (Nakit/Mevduat
//                sayılmaz): her yerde YALNIZ canlı değişim (getDailyChange); kapalı
//                varlık, kategori ve onların toplama katkısı hiç gösterilmez; soluk yok.
//   'sonSeans' → hiçbir varlık canlı değil: varlık, kategori, seçili kart ve toplamda
//                son seansın değişimi, SOLUK ve "son seans" etiketiyle.
//   null       → portföy boş.
// Kip HER ZAMAN bütün portföyden hesaplanır; kategori ya da varlık seçilince de aynı kip.
export function gunlukDegisimKipi(assets, nowMs = Date.now()) {
  const liste = (assets || []).filter(Boolean);
  if (liste.length === 0) return null;
  for (const a of liste) {
    if (piyasasiz(a)) continue;
    if (canliSeansta(a, nowMs) && getDailyChange(a, getAssetMarketStatus(a, nowMs))) return 'canli';
  }
  return 'sonSeans';
}

// AÇIK KARAR — tek bayrak (Orçun, 17 Kas: "bir kategori açık ve diğerleri kapalıyken …
// varlıkların … son seans günlük değişimleri soluk olarak gösterilsin mi gösterilmesin mi
// … best practice araştırması yapalım"). Canlı kipte KAPALI varlığın SATIRINDA (kategori
// satırı, seçili kategori/varlık kartı, varlık listesi) son seans soluk gösterilsin mi.
// TOPLAM bundan etkilenmez: canlı kipte toplam canlılardan + seansı BUGÜN kapananlardan (TR 00:00'a dek; Orçun 19 Kas), parlak renkte.
// KARAR (Orçun, 17 Kas ~05:22Z, Tuna iletti): "Günlük değişim her halükarda olsun. Piyasa
// kapalı iken de açıkken de. Canlılar canlı renkte, … kapalı olanları da soluk renkte olsun."
export const KAPALI_SATIRDA_SON_SEANS = true;

// Bir varlık kümesinin (tek varlık, kategori ya da toplam) günlük değişimi, kipe göre.
// Dönüş: aggregateDailyChange biçimi + { soluk, eksik }; gösterilecek değişim yoksa null.
// `satir: true` → kategori satırı / seçili kart (KAPALI_SATIRDA_SON_SEANS'a tabi);
// toplam rozet `satir` vermez.
export function gunlukDegisimToplami(assets, kip, nowMs = Date.now(), { satir = false, kapaliSonSeans = KAPALI_SATIRDA_SON_SEANS } = {}) {
  if (kip === 'canli') {
    // Toplam: ŞU AN canlı piyasalar + piyasasız mevduat + seansı BUGÜN kapanmış piyasalar
    // (TR 00:00'a dek günün değişimi kalır; Orçun 19 Kas). Satır (kategori/kart) eskisi gibi:
    // kapanmış piyasanın satırı aşağıdaki soluk yoldan gelir.
    const gunIcinde = (x) => x && (piyasasiz(x) || canliSeansta(x, nowMs) || (!satir && bugunKapandi(x, nowMs)));
    const a = aggregateDailyChange((assets || []).filter(gunIcinde), nowMs);
    if (!a) {
      if (!(satir && kapaliSonSeans)) return null;
      const s = aggregateGunlukDegisim(assets, nowMs);
      return s ? { ...s, soluk: true } : null;
    }
    // eksik: canlı değişimi olmayan (nakit/mevduat dışı, miktarlı) varlık — kapsam işareti için.
    let eksik = 0;
    for (const x of assets || []) {
      if (piyasasiz(x) || !(getEffectiveQty(x) > 0)) continue;
      if (!gunIcinde(x) || !getDailyChange(x, getAssetMarketStatus(x, nowMs))) eksik++;
    }
    return { ...a, soluk: false, eksik };
  }
  if (kip === 'sonSeans') {
    const a = aggregateGunlukDegisim(assets, nowMs);
    // Yalnız piyasasız kayıtlar (mevduat) her gün işler → her zaman parlak (18 Kas).
    const hepsiPiyasasiz = (assets || []).length > 0 && (assets || []).every(piyasasiz);
    return a ? { ...a, soluk: !hepsiPiyasasiz } : null;
  }
  return null;
}

// Varlık satırı için tek varlığın değişimi, kipe göre: { pct, diff, soluk } ya da null.
export function varlikGunlukDegisimi(asset, kip, nowMs = Date.now(), { kapaliSonSeans = KAPALI_SATIRDA_SON_SEANS } = {}) {
  const canli = getDailyChange(asset, getAssetMarketStatus(asset, nowMs));
  if (kip === 'canli') {
    if (canli && (piyasasiz(asset) || canliSeansta(asset, nowMs))) return { pct: canli.pct, diff: canli.diff, soluk: false };
    if (!kapaliSonSeans) return null;
    // Kapanış sonrası: günün (biten seansın) değişimi soluk; tam kapalı: son seans soluk.
    const o = canli || getOncekiSeansDegisimi(asset, nowMs);
    return o ? { pct: o.pct, diff: o.diff, soluk: true } : null;
  }
  if (kip === 'sonSeans') {
    const d = canli || getOncekiSeansDegisimi(asset, nowMs);
    // Mevduat her gün faiz işler, piyasası yok → her zaman parlak (18 Kas).
    return d ? { pct: d.pct, diff: d.diff, soluk: !(canli && piyasasiz(asset)) } : null;
  }
  return null;
}

// ── Veri doğrulama ────────────────────────────────────────────────────────
// Kaynaktan gelen fiyat mevcut güvenilir kaydı ezebilir mi?
// Sıfır/negatif/NaN/sonsuz reddedilir; mevcut bir referans varsa maxPct'ten
// fazla sapan değer "veri bozuk" sayılır ve yazılmaz.
export function isPlausiblePrice(next, reference, maxPct) {
  const n = parseFloat(next);
  if (!(n > 0) || !isFinite(n)) return false;
  const r = parseFloat(reference);
  if (!(r > 0) || !isFinite(r)) return true; // karşılaştıracak güvenilir kayıt yok → kabul
  return Math.abs(n - r) / r <= maxPct;
}

// Önceki seans kapanışı tarihsiz gelen (referansı TR 00:00 miladı olan) tipler.
const TAKVIMSIZ_TIPLER = new Set(['Kripto', 'Emtia', 'Doviz']);

// Tür bazlı oynaklık toleransı — tek günde fiziksel olarak mümkün olanın üstü.
export const PLAUSIBLE_MAX_PCT = {
  BIST:   0.30,
  YHisse: 0.40,
  Fon:    0.20,
  Emtia:  0.35,
  Doviz:  0.25,
  Kripto: 0.60,
};
export function maxPctFor(type) {
  return PLAUSIBLE_MAX_PCT[type] ?? 0.50;
}

// ── GÜN İÇİ ALIM/SATIM GÜNLÜK DEĞİŞİMİ DEĞİŞTİRMEZ (Tuna kararı, Orçun onayı, 19 Kas 2026) ──
// Etiket "KATKILAR HARİÇ" diyor; eskiden mevcut varlığa lot eklemek, eklenen lota günün
// TÜM hareketini yazıyordu (referans önceki kapanış, miktar arttı → TL farkı sıçradı);
// satış da günün o ana kadarki kazancını siliyordu. Kural: işlem anında günlük TL farkı
// AYNEN kalır; işlemden sonra yeni miktar yalnız kendi hareketini ekler.
// Yöntem: o günün değişim referansı (canlıda `dayOpenNative`, kapalıda son seansın
// referansı) miktarla ağırlıklandırılır, işlem fiyatı = o anki fiyat:
//   yeniRef = (eskiMiktar × ref + Δmiktar × fiyat) / yeniMiktar
//   → yeniMiktar × (fiyat − yeniRef) = eskiMiktar × (fiyat − ref)   (fark değişmez)
// Yeni alan YOK; referans ertesi seansta zaten yeniden kilitlenir.
// İstisnalar (dokunulmaz): mevduat (vade takvimi), TL nakit, miktar 0'a inen satış,
// ayın ilk günü TL referanslı tipler (`dayOpenNative` o gün ay başı fiyatı olarak da
// okunur — getCanonicalMonthOpen), referansı negatife düşüren aşırı uç satış.
function oncekiSeansReferansAlani(asset, nowMs) {
  const a = asset && dovizNakitMi(asset) ? { ...fiyatKimligi(asset), value: asset.value } : asset;
  if (!getOncekiSeansDegisimi(asset, nowMs)) return null;
  const takvimsiz = TAKVIMSIZ_TIPLER.has(a.type);
  const son = takvimsiz ? a.kapanisSeansDate : sonTamamlananSeans(a, nowMs);
  const dogum = a.bornSessionDate ? String(a.bornSessionDate) : null;
  if (dogum && (!son || dogum > son)) return null; // değişim zaten 0 (kapalı dönemde eklendi)
  if (dogum && dogum === son && a.refSessionDate === son && parseFloat(a.dayOpenNative) > 0) return 'dayOpenNative';
  if (parseFloat(a.kapanisOncekiNative) > 0) return 'kapanisOncekiNative';
  if (!takvimsiz && a.refSessionDate === son && parseFloat(a.dayOpenNative) > 0) return 'dayOpenNative';
  return null;
}

export function gunIciIslemReferansi(onceki, sonraki, nowMs = Date.now()) {
  if (!onceki || !sonraki || sonraki.type === 'Mevduat') return sonraki;
  if (sonraki.type === 'Nakit' && !dovizNakitMi(sonraki)) return sonraki;
  const qEski = getEffectiveQty(onceki);
  const qYeni = getEffectiveQty(sonraki);
  if (!(qEski > 0) || !(qYeni > 0) || Math.abs(qYeni - qEski) < 1e-12) return sonraki;
  const fiyat = parseFloat(sonraki.unitPriceNative);
  if (!(fiyat > 0) || !isFinite(fiyat)) return sonraki;
  const kimlik = dovizNakitMi(sonraki) ? fiyatKimligi(sonraki) : sonraki;
  const st = getAssetMarketStatus(sonraki, nowMs); // getDailyChange ile aynı çağrı
  let alan = null;
  if (canRenderDailyChange(sonraki, st)) {
    if (isFirstDayOfMonthTR(nowMs) && st.refCurrency === 'TRY') return sonraki;
    alan = 'dayOpenNative';
  } else {
    alan = oncekiSeansReferansAlani(onceki, nowMs);
  }
  if (!alan) return sonraki;
  const ref = parseFloat(onceki[alan]);
  if (!(ref > 0) || !isFinite(ref)) return sonraki;
  const yeniRef = (qEski * ref + (qYeni - qEski) * fiyat) / qYeni;
  if (!(yeniRef > 0) || !isFinite(yeniRef)) return sonraki;
  return { ...sonraki, [alan]: String(roundNative(yeniRef, kimlik.type)) };
}
