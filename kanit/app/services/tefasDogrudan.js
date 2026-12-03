// ═══════════════════════════════════════════════════════════════════════════
// FÖY — FON FİYATI TELEFONDAN DOĞRUDAN TEFAS (veri lisansı faz 1, 3 Ara 2026)
//
// Orçun, 2 Ara: "Fon fiyatlarını kullanıcının telefonu doğrudan tefastan alsın.
// Bu da eğer kullanıcı deneyimi açısından bir şey değiştirmeyecekse bunu da
// onaylıyorum." Şart: kullanıcı fark görmez (kule ajanda/mergen--lisans-faz1).
//
// ESKİ YOL: foy-fon-updater- (GitHub Actions) TEFAS'ın toplu listesini her iş günü
// çekip açık bir Gist'e yazıyor, her fonun günlük fiyatını açık bir depoda
// (gecmis/<KOD>.json) biriktiriyordu; uygulama ikisini okuyordu. Bu, TEFAS verisinin
// bizim tarafımızdan YENİDEN YAYINI demekti.
// YENİ YOL: telefon aynı TEFAS uçlarını KENDİ isteğiyle çağırır, sonuç cihazda kalır.
//   · Günlük liste: fonGnlBlgSiraliGetirDosya — güncelleyicinin kullandığı uç ve
//     sorgunun birebir aynısı (bugün, YAT ve EMK). Fon başına istek YOK.
//   · "Son bilineni taşı": güncelleyicinin kuralı (update_fon.py son_bilineni_tasi)
//     aynen — bugünkü listede olmayan fon, son 3 iş günü içindeki son GERÇEK TEFAS
//     fiyatıyla listede kalır (geç fiyatlanan fon sepetleri sabah düşmesin).
//   · Geçmiş: fonFiyatBilgiGetir {fonKodu, dil, periyod} — fon başına, YALNIZ
//     grafiğe/referansa gerektiğinde, günde en fazla bir kez, cihazda önbellekli.
//
// HIZ SINIRI: TEFAS aynı IP'den art arda gelen isteklere 429 veriyor (bulut IP'sinde
// ~6 hızlı istekten sonra; ölçüm foy-fon-updater- claude/faz1-kanit). Bu yüzden TÜM
// TEFAS istekleri tek kuyruktan, aralıklı geçer (tefasSirada) ve 429 gelince kuyruk
// bir süre durur; o sürede uygulama son bilinen fiyatla çalışır (bugünkü davranış).
//
// Bu dosya fiyat YAZMAZ ve App.js durumuna dokunmaz; saf + enjekte edilebilir fetch.
// ═══════════════════════════════════════════════════════════════════════════

export const TEFAS_LISTE_URL = 'https://www.tefas.gov.tr/api/funds/fonGnlBlgSiraliGetirDosya';
export const TEFAS_GECMIS_URL = 'https://www.tefas.gov.tr/api/funds/fonFiyatBilgiGetir';

export const TASIMA_IS_GUNU = 3;          // update_fon.py ile aynı
export const ISTEK_ARASI_MS = 1500;       // kuyruk: iki TEFAS isteği arası en az
let istekArasiMs = ISTEK_ARASI_MS;
export function _istekAraliginiAyarla(ms) { istekArasiMs = ms; }   // yalnız testler
export const BEKLEME_429_MS = 60000;      // 429 sonrası kuyruğun durduğu süre
const ZAMAN_ASIMI_MS = 20000;             // liste ~450 KB; yavaş hatta takılmasın
export const PERIYOTLAR = [1, 3, 6, 12, 36, 60];   // TEFAS'ın kabul ettiği ay sayıları

// ── Tarih yardımcıları (TSİ, saf) ─────────────────────────────────────────
export function trGunAnahtari(ms) {               // 'YYYY-MM-DD' (TSİ)
  const d = new Date(ms + 3 * 3600000);
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}-${String(d.getUTCDate()).padStart(2, '0')}`;
}
const tefasTarih = (anahtar) => anahtar.replace(/-/g, '');   // 'YYYYMMDD'

// update_fon.py onceki_is_gunu: hafta sonunu atlar (resmî tatil bilinmez — aynı).
export function oncekiIsGunu(anahtar) {
  const d = new Date(anahtar + 'T00:00:00Z');
  do { d.setUTCDate(d.getUTCDate() - 1); } while (d.getUTCDay() === 0 || d.getUTCDay() === 6);
  return d.toISOString().slice(0, 10);
}

// update_fon.py is_gunu_farki: (eski, yeni] aralığındaki Pzt–Cum sayısı.
export function isGunuFarki(eski, yeni) {
  const a = new Date(eski + 'T00:00:00Z'), b = new Date(yeni + 'T00:00:00Z');
  let n = 0;
  while (a < b) {
    a.setUTCDate(a.getUTCDate() + 1);
    const g = a.getUTCDay();
    if (g !== 0 && g !== 6) n++;
  }
  return n;
}

// ── Biçim: TEFAS satırları → [[KOD, Ad, fiyat]] (update_fon.py foy_bicimi) ──
const yuvarla6 = (v) => Math.round(v * 1e6) / 1e6;
export function foyBicimi(satirlar) {
  const out = [];
  for (const f of Array.isArray(satirlar) ? satirlar : []) {
    const fiyat = Number(f?.fiyat);
    if (!f || typeof f.fonKodu !== 'string' || !(fiyat > 0) || !isFinite(fiyat)) continue;
    out.push([f.fonKodu, String(f.fonUnvan ?? f.fonKodu), yuvarla6(fiyat)]);
  }
  return out;
}

// update_fon.py emk_ayikla: YAT'ta da olan EMK kodu atılır.
export function emkAyikla(yat, emk) {
  const yatKod = new Set(yat.map((s) => s[0]));
  return emk.filter((s) => !yatKod.has(s[0]));
}

// update_fon.py son_bilineni_tasi + aday_listesi, arşiv yerine "son gerçek fiyat"
// haritasıyla: sonFiyat = { KOD: [gun, fiyat] } (önceki günlerin TEFAS listelerinden).
// adaylar: sıralı [[KOD, Ad, fiyat]] — önce önceki liste, sonra önceki iş günleri.
export function sonBilineniTasi(bugunku, adaylar, bugunAnahtar, { haric = [], sonFiyat = {} } = {}) {
  const var_ = new Set([...bugunku.map((s) => s[0]), ...haric]);
  const tasinan = [];
  for (const s of adaylar || []) {
    const kod = s[0];
    if (var_.has(kod)) continue;
    const son = sonFiyat[kod];
    if (!son || !(son[1] > 0) || son[0] > bugunAnahtar || isGunuFarki(son[0], bugunAnahtar) > TASIMA_IS_GUNU) continue;
    tasinan.push([kod, s[1], son[1]]);
    var_.add(kod);
  }
  return tasinan;
}

// ── İstek kuyruğu (tüm TEFAS çağrıları) ───────────────────────────────────
let kuyrukSonu = Promise.resolve();
let sonIstekMs = 0;
let durdurBitisMs = 0;
const uyu = (ms) => new Promise((r) => setTimeout(r, ms));

export function _kuyruguSifirla() { kuyrukSonu = Promise.resolve(); sonIstekMs = 0; durdurBitisMs = 0; }
export function tefasDurduMu(nowMs = Date.now()) { return nowMs < durdurBitisMs; }

// İş sıraya girer; 429 ile durmuşsa hiç istek atılmadan null döner (son bilinen kalır).
export function tefasSirada(is, { simdi = () => Date.now(), bekle = uyu } = {}) {
  const sonuc = kuyrukSonu.then(async () => {
    if (simdi() < durdurBitisMs) return null;
    const ara = sonIstekMs + istekArasiMs - simdi();
    if (ara > 0) await bekle(ara);
    sonIstekMs = simdi();
    try {
      const r = await is();
      if (r && r.durum === 429) { durdurBitisMs = simdi() + BEKLEME_429_MS; return null; }
      return r ? r.veri : null;
    } catch (_) { return null; }
  });
  kuyrukSonu = sonuc.catch(() => null);
  return sonuc;
}

async function postJson(fetchFn, url, govde, referer) {
  const c = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const t = c ? setTimeout(() => c.abort(), ZAMAN_ASIMI_MS) : null;
  try {
    const r = await fetchFn(url, {
      method: 'POST',
      headers: { 'User-Agent': 'Mozilla/5.0', 'Content-Type': 'application/json', Accept: 'application/json',
                 Origin: 'https://www.tefas.gov.tr', Referer: referer },
      body: JSON.stringify(govde),
      ...(c ? { signal: c.signal } : {}),
    });
    if (!r) return null;
    if (r.status === 429) return { durum: 429 };
    if (!r.ok) return null;
    return { durum: r.status, veri: await r.json() };
  } catch (_) {
    return null;
  } finally {
    if (t) clearTimeout(t);
  }
}

// ── Günlük liste ──────────────────────────────────────────────────────────
// TEFAS toplu listesi, bir gün ya da gün aralığı + tip → ham satırlar | null (hata/429/bozuk).
// Veri yok (hafta sonu, henüz yayınlanmamış gün) → [].
async function tefasHam(tip, basGun, bitGun, { fetchFn = fetch, sira = tefasSirada } = {}) {
  const veri = await sira(() => postJson(fetchFn, TEFAS_LISTE_URL, {
    dil: 'TR', fonTipi: tip, fonKod: null, fonGrup: null,
    basTarih: tefasTarih(basGun), bitTarih: tefasTarih(bitGun),
    fonTurAciklama: null, fonTurKod: null, fonUnvanTip: null, kurucuKod: null, sfonTurKod: null,
  }, `https://www.tefas.gov.tr/tr/fon-verileri?fundType=${tip}`));
  if (!veri || !Array.isArray(veri.resultList)) return null;
  return veri.resultList;
}

// Bir gün + tip için TEFAS listesi → [[KOD, Ad, fiyat]] | null — güncelleyicinin sorgusunun birebiri.
export async function tefasListe(tip, gunAnahtar, ops = {}) {
  const ham = await tefasHam(tip, gunAnahtar, gunAnahtar, ops);
  return ham ? foyBicimi(ham) : null;
}

// Önceki TASIMA_IS_GUNU iş gününün listesi TEK aralık sorgusuyla (ölçüm: 3 gün YAT 1,3 MB, EMK 0,3 MB;
// gün gün 6 istek yerine 2 — TEFAS liste ucu art arda ~6 istekte 429 verebiliyor). Geçmiş günler
// gün içinde değişmez → TSİ günü başına bir kez. Döner: { adaylar: [[KOD, Ad, fiyat]] (yeniden
// eskiye), sonFiyat: { KOD: [gün, fiyat] } (en yeni gerçek fiyat) } | null.
const aralikOnbellek = new Map();   // `${tip}|${bugun}` → sonuç
export function _listeOnbellegiSifirla() { aralikOnbellek.clear(); }

async function oncekiGunler(tip, bugun, ops) {
  const k = `${tip}|${bugun}`;
  if (aralikOnbellek.has(k)) return aralikOnbellek.get(k);
  const gunler = [];
  for (let g = bugun, i = 0; i < TASIMA_IS_GUNU; i++) { g = oncekiIsGunu(g); gunler.push(g); }
  const ham = await tefasHam(tip, gunler[gunler.length - 1], gunler[0], ops);
  if (!ham) return null;
  const satirlar = ham
    .map((f) => ({ g: String(f?.tarih ?? '').slice(0, 10), s: foyBicimi([f])[0] }))
    .filter((x) => x.s && /^\d{4}-\d{2}-\d{2}$/.test(x.g))
    .sort((x, y) => (x.g < y.g ? 1 : x.g > y.g ? -1 : 0));
  const sonFiyat = {};
  for (const { g, s } of satirlar) if (!sonFiyat[s[0]]) sonFiyat[s[0]] = [g, s[2]];
  const sonuc = { adaylar: satirlar.map((x) => x.s), sonFiyat };
  for (const eskiK of [...aralikOnbellek.keys()]) if (!eskiK.endsWith('|' + bugun)) aralikOnbellek.delete(eskiK);
  aralikOnbellek.set(k, sonuc);       // yalnız bugünün aralıkları tutulur
  return sonuc;
}

/**
 * Güncelleyicinin Gist'e yazdığı listenin TELEFONDA kurulmuş hâli (update_fon.py main).
 *   onceki: { yat, emk } — bu cihazda en son kurulan liste (güncelleyicinin "önceki Gist"i)
 * Döner: { yat, emk } (emk null → EMK alınamadı; uygulama o gün BES'e dokunmaz) | null.
 * YAT alınamazsa null (Gist çekimi başarısız gibi — uygulama eldekiyle sürer).
 * İstek: günün ilk kurulumunda 4 (bugün YAT, bugün EMK, önceki 3 iş günü YAT ve EMK),
 * sonrakilerde 2 (yalnız bugün). Taşıma listesi alınamazsa güncelleyicinin hata kuralı:
 * o tur taşıma yapılmaz, bugünkü liste kullanılır.
 */
export async function gunlukFonListesi({ nowMs = Date.now(), onceki = null, fetchFn = fetch, sira = tefasSirada } = {}) {
  const ops = { fetchFn, sira };
  const bugun = trGunAnahtari(nowMs);
  const yat = await tefasListe('YAT', bugun, ops);
  if (!yat) return null;
  let emk = await tefasListe('EMK', bugun, ops);
  if (emk) emk = emkAyikla(yat, emk);

  const tasi = async (tip, bugunku, oncekiListe, haric) => {
    const o = await oncekiGunler(tip, bugun, ops);
    if (!o) return [];
    // Adaylar: önce önceki liste, sonra önceki iş günleri (yeniden eskiye) — aday_listesi sırası.
    return sonBilineniTasi(bugunku, [...(oncekiListe || []), ...o.adaylar], bugun, { haric, sonFiyat: o.sonFiyat });
  };
  // Dışlamalar update_fon.py ile aynı: YAT taşımasında bugünkü EMK kodları, EMK taşımasında
  // son YAT listesi; sonda taşıma sonrası çakışan EMK kodu atılır.
  const yatSon = yat.concat(await tasi('YAT', yat, onceki?.yat, (emk || []).map((s) => s[0])));
  const emkSon = emk ? emkAyikla(yatSon, emk.concat(await tasi('EMK', emk, onceki?.emk, yatSon.map((s) => s[0])))) : null;
  if (emkSon) emkKodlariniAyarla(emkSon.map((s) => s[0]));
  return { yat: yatSon, emk: emkSon };
}

// ── Fon geçmişi ───────────────────────────────────────────────────────────
// Başlangıcı kapsayan en küçük periyot (ay). 5 yıldan eskisi istenirse 60.
export function periyotSec(baslangicMs, nowMs) {
  const ay = (nowMs - baslangicMs) / (30.44 * 86400000);
  for (const p of PERIYOTLAR) if (ay <= p - 0.1) return p;   // ~3 gün pay: periyot takvim ayıdır
  return 60;
}

// TEFAS geçmiş satırları → { 'YYYY-MM-DD': fiyat }
export function gecmisHaritasi(satirlar) {
  const out = {};
  for (const r of Array.isArray(satirlar) ? satirlar : []) {
    const g = String(r?.tarih ?? '').slice(0, 10);
    const f = Number(r?.fiyat);
    if (/^\d{4}-\d{2}-\d{2}$/.test(g) && f > 0 && isFinite(f)) out[g] = f;
  }
  return out;
}

const gecmisOnbellek = new Map();   // kod → { periyot, gun, daily, ts } ya da { soz }
export function _gecmisOnbellegiSifirla() { gecmisOnbellek.clear(); }
const BASARISIZ_TEKRAR_MS = 5 * 60 * 1000;
const YENIDEN_SOR_MS = 30 * 60 * 1000;

/**
 * Fonun günlük fiyat geçmişi { 'YYYY-MM-DD': fiyat } | null.
 * Aynı TSİ gününde ve yeterli periyotla alınmışsa ağa gitmez; aynı anda gelen
 * çağrılar tek isteği paylaşır. Başarısız deneme 5 dk içinde tekrarlanmaz.
 */
export async function fonGecmisi(kod, { baslangicMs = null, gerekenGun = null, nowMs = Date.now(), fetchFn = fetch, sira = tefasSirada } = {}) {
  const k = String(kod || '').trim().toUpperCase();
  if (!/^[A-Z0-9]{3}$/.test(k)) return null;
  const istenen = periyotSec(baslangicMs ?? nowMs - 31 * 86400000, nowMs);
  const bugun = trGunAnahtari(nowMs);
  const e = gecmisOnbellek.get(k);
  if (e?.soz && e.periyot >= istenen) return e.soz;
  // gerekenGun (ör. günlük referansın seansı) önbellekte yoksa ve önbellek 30 dk'dan eskiyse
  // yeniden sorulur: sabah alınan geçmişte bugünün NAV'ı henüz yoktur (TEFAS ~09:30'da yayınlar).
  const eksik = gerekenGun && e?.daily && !(gerekenGun in e.daily) && nowMs - e.ts >= YENIDEN_SOR_MS;
  if (e?.daily && e.gun === bugun && e.periyot >= istenen && !eksik) return e.daily;
  if (e && !e.daily && !e.soz && e.periyot >= istenen && nowMs - e.ts < BASARISIZ_TEKRAR_MS) return null;

  const periyot = Math.max(istenen, e?.periyot && e.gun === bugun ? e.periyot : 0);
  const soz = (async () => {
    const veri = await sira(() => postJson(fetchFn, TEFAS_GECMIS_URL,
      { fonKodu: k, dil: 'TR', periyod: periyot },
      `https://www.tefas.gov.tr/tr/fon-detayli-analiz?fonKod=${k}`));
    let daily = gecmisHaritasi(veri?.resultList);
    // TEFAS bu fonu HİÇ tanımıyorsa (boş liste — hata ya da 429 değil): kapanmış fon.
    if (Object.keys(daily).length === 0 && Array.isArray(veri?.resultList) && veri.resultList.length === 0) {
      daily = (await kapanmisFonGecmisi(k, fetchFn)) || {};
    }
    const dolu = Object.keys(daily).length > 0;
    gecmisOnbellek.set(k, dolu ? { periyot, gun: bugun, daily, ts: nowMs }
                               : (e?.daily ? e : { periyot, gun: bugun, daily: null, ts: nowMs }));
    return dolu ? daily : (e?.daily ?? null);
  })();
  gecmisOnbellek.set(k, { periyot, soz, ts: nowMs });
  return soz;
}

// ── Kapanmış fon: eski arşiv + cihazda kalıcı kopya ───────────────────────
// Ölçüm (3 Ara 2026, claude/faz1-kanit): kapanan 15 fonun (HNC, GSO, ZCH…) geçmişini TEFAS
// hiçbir uçta vermiyor. Elinde böyle fon olan kullanıcının fon grafiği boşalır, kapsam kuralı
// yüzünden TOPLAM grafik gizlenirdi. Tuna 2 Ara 21:31Z kararı: TEFAS boş dönerse bu sürümde hâlâ
// açık olan eski arşivden oku ve okunanı CİHAZDA KALICI sakla (kapanmış fonun geçmişi bir daha
// değişmez) — arşiv kapandığında güncellemiş kullanıcıda fark 0 kalır.
// Depo App.js'te AsyncStorage'a bağlanır (STORAGE_KEYS.kapanmisFonGecmisi); bağlanmazsa yalnız arşiv.
let kaliciDepo = null;   // { oku: async () => { KOD: {gün: fiyat} } | null, yaz: async (obj) => void }
export function kapanmisFonDeposunuBagla(d) { kaliciDepo = d || null; }
export const ESKI_ARSIV_URL = (k) => `https://raw.githubusercontent.com/horcun/foy-fon-updater-/main/gecmis/${k}.json`;

export async function kapanmisFonGecmisi(kod, fetchFn = fetch) {
  let hepsi = null;
  try { hepsi = kaliciDepo ? await kaliciDepo.oku() : null; } catch (_) { hepsi = null; }
  const kayitli = hepsi && typeof hepsi === 'object' ? hepsi[kod] : null;
  if (kayitli && Object.keys(kayitli).length > 0) return kayitli;
  const c = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const t = c ? setTimeout(() => c.abort(), ZAMAN_ASIMI_MS) : null;
  let daily = {};
  try {
    // ⚠️ Depo adının sonundaki tire kasıtlı (gerçek ad `foy-fon-updater-`).
    const r = await fetchFn(`${ESKI_ARSIV_URL(kod)}?_=${Date.now()}`, {
      headers: { 'User-Agent': 'Mozilla/5.0', Accept: 'application/json' }, ...(c ? { signal: c.signal } : {}),
    });
    const j = r && r.ok ? await r.json() : null;
    for (const [g, v] of Object.entries(j?.daily && typeof j.daily === 'object' ? j.daily : {})) {
      const f = Number(v);
      if (/^\d{4}-\d{2}-\d{2}$/.test(g) && f > 0 && isFinite(f)) daily[g] = f;
    }
  } catch (_) { daily = {}; } finally { if (t) clearTimeout(t); }
  if (Object.keys(daily).length === 0) return null;
  try { if (kaliciDepo) await kaliciDepo.yaz({ ...(hepsi && typeof hepsi === 'object' ? hepsi : {}), [kod]: daily }); } catch (_) { /* yazılamazsa bir dahaki sefer yine arşiv */ }
  return daily;
}

// ── Eski arşivin başladığı gün (kırpma) ───────────────────────────────────
// Eski açık arşiv (foy-fon-updater-/gecmis) yatırım fonlarında 31 Tem 2026'dan, BES
// fonlarında 12 Eki 2026'dan, altın sertifikasında 9 Eki 2026'dan başlıyordu. TEFAS ve İş
// Yatırım daha eskisini de veriyor; kullanıcı grafiğinde fark görmesin diye o günlerden
// öncesi kırpılır (Orçun 2 Ara: "Kullanıcı deneyimi açısından hiçbir fark olmayacak").
// Kırpmayı kaldırmak bir karar işidir (Tuna/Orçun) — kaldırılırsa geçmiş tarihli varlığın
// grafiği o tarihlere de doğru fiyatla uzar.
export const GECMIS_ALT_SINIR = { YAT: '2026-07-31', EMK: '2026-10-12', ALTINS1: '2026-10-09' };
const emkKodlari = new Set();       // gunlukFonListesi her başarılı turda tazeler
export function emkKodlariniAyarla(kodlar) { emkKodlari.clear(); for (const k of kodlar || []) emkKodlari.add(k); }

export function gecmisKirp(kod, daily) {
  if (!daily) return null;
  const k = String(kod || '').toUpperCase();
  const sinir = GECMIS_ALT_SINIR[k] ?? (emkKodlari.has(k) ? GECMIS_ALT_SINIR.EMK : GECMIS_ALT_SINIR.YAT);
  const out = {};
  for (const [g, v] of Object.entries(daily)) if (g >= sinir) out[g] = v;
  return Object.keys(out).length > 0 ? out : null;
}
