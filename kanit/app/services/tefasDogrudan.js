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
    const ara = sonIstekMs + ISTEK_ARASI_MS - simdi();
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
      headers: { 'Content-Type': 'application/json', Accept: 'application/json',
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
// Bir gün + tip için TEFAS listesi → [[KOD, Ad, fiyat]] | null (hata/429).
export async function tefasListe(tip, gunAnahtar, { fetchFn = fetch, sira = tefasSirada } = {}) {
  const veri = await sira(() => postJson(fetchFn, TEFAS_LISTE_URL, {
    dil: 'TR', fonTipi: tip, fonKod: null, fonGrup: null,
    basTarih: tefasTarih(gunAnahtar), bitTarih: tefasTarih(gunAnahtar),
    fonTurAciklama: null, fonTurKod: null, fonUnvanTip: null, kurucuKod: null, sfonTurKod: null,
  }, `https://www.tefas.gov.tr/tr/fon-verileri?fundType=${tip}`));
  // Veri yok (hafta sonu, henüz yayınlanmamış gün) → [] ; hata/429/bozuk yanıt → null.
  if (!veri || !Array.isArray(veri.resultList)) return null;
  return foyBicimi(veri.resultList);
}

// Önceki iş günlerinin listeleri gün içinde değişmez → TSİ günü başına bir kez.
const gecmisListeOnbellek = new Map();   // `${tip}|${gun}` → liste
export function _listeOnbellegiSifirla() { gecmisListeOnbellek.clear(); }

async function eskiGunListesi(tip, gun, ops) {
  const k = `${tip}|${gun}`;
  if (gecmisListeOnbellek.has(k)) return gecmisListeOnbellek.get(k);
  const l = await tefasListe(tip, gun, ops);
  if (l) gecmisListeOnbellek.set(k, l);
  if (gecmisListeOnbellek.size > 24) gecmisListeOnbellek.delete(gecmisListeOnbellek.keys().next().value);
  return l;
}

/**
 * Güncelleyicinin Gist'e yazdığı listenin TELEFONDA kurulmuş hâli.
 *   onceki: { yat, emk } — bu cihazda en son kurulan liste (güncelleyicinin "önceki Gist"i)
 * Döner: { yat, emk } (emk null → EMK alınamadı; uygulama o gün BES'e dokunmaz) | null.
 * YAT alınamazsa null (Gist çekimi başarısız gibi — uygulama eldekiyle sürer).
 */
export async function gunlukFonListesi({ nowMs = Date.now(), onceki = null, fetchFn = fetch, sira = tefasSirada } = {}) {
  const ops = { fetchFn, sira };
  const bugun = trGunAnahtari(nowMs);
  const yat = await tefasListe('YAT', bugun, ops);
  if (!yat) return null;
  let emk = await tefasListe('EMK', bugun, ops);
  if (emk) emk = emkAyikla(yat, emk);

  // Son bilineni taşı: önceki TASIMA_IS_GUNU iş gününün listeleri (gün başına bir kez çekilir).
  const gunler = [];
  for (let g = bugun, i = 0; i < TASIMA_IS_GUNU; i++) { g = oncekiIsGunu(g); gunler.push(g); }
  const tasi = async (tip, bugunku, oncekiListe, haric) => {
    const sonFiyat = {};
    const adaylar = [...(oncekiListe || [])];
    for (const g of gunler) {                         // yeniden eskiye: ilk bulunan en yeni
      const l = await eskiGunListesi(tip, g, ops);
      for (const s of l || []) {
        if (!sonFiyat[s[0]]) sonFiyat[s[0]] = [g, s[2]];
        adaylar.push(s);
      }
    }
    return sonBilineniTasi(bugunku, adaylar, bugun, { haric, sonFiyat });
  };
  const yatSon = yat.concat(await tasi('YAT', yat, onceki?.yat));
  const emkSon = emk ? emk.concat(await tasi('EMK', emk, onceki?.emk, yatSon.map((s) => s[0]))) : null;
  return { yat: yatSon, emk: emkSon };
}

// ── Fon geçmişi ───────────────────────────────────────────────────────────
// Başlangıcı kapsayan en küçük periyot (ay). 5 yıldan eskisi istenirse 60.
export function periyotSec(baslangicMs, nowMs) {
  const ay = (nowMs - baslangicMs) / (30.44 * 86400000);
  for (const p of PERIYOTLAR) if (ay <= p - 0.25) return p;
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

/**
 * Fonun günlük fiyat geçmişi { 'YYYY-MM-DD': fiyat } | null.
 * Aynı TSİ gününde ve yeterli periyotla alınmışsa ağa gitmez; aynı anda gelen
 * çağrılar tek isteği paylaşır. Başarısız deneme 5 dk içinde tekrarlanmaz.
 */
export async function fonGecmisi(kod, { baslangicMs = null, nowMs = Date.now(), fetchFn = fetch, sira = tefasSirada } = {}) {
  const k = String(kod || '').trim().toUpperCase();
  if (!/^[A-Z0-9]{3}$/.test(k)) return null;
  const istenen = periyotSec(baslangicMs ?? nowMs - 31 * 86400000, nowMs);
  const bugun = trGunAnahtari(nowMs);
  const e = gecmisOnbellek.get(k);
  if (e?.soz && e.periyot >= istenen) return e.soz;
  if (e?.daily && e.gun === bugun && e.periyot >= istenen) return e.daily;
  if (e && !e.daily && !e.soz && e.periyot >= istenen && nowMs - e.ts < BASARISIZ_TEKRAR_MS) return null;

  const periyot = Math.max(istenen, e?.periyot && e.gun === bugun ? e.periyot : 0);
  const soz = (async () => {
    const veri = await sira(() => postJson(fetchFn, TEFAS_GECMIS_URL,
      { fonKodu: k, dil: 'TR', periyod: periyot },
      `https://www.tefas.gov.tr/tr/fon-detayli-analiz?fonKod=${k}`));
    const daily = gecmisHaritasi(veri?.resultList);
    const dolu = Object.keys(daily).length > 0;
    gecmisOnbellek.set(k, dolu ? { periyot, gun: bugun, daily, ts: nowMs }
                               : (e?.daily ? e : { periyot, gun: bugun, daily: null, ts: nowMs }));
    return dolu ? daily : (e?.daily ?? null);
  })();
  gecmisOnbellek.set(k, { periyot, soz, ts: nowMs });
  return soz;
}
