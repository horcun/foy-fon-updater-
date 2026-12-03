// (a) Güncel fiyat + arama listesi: eski yol (Gist) ↔ yeni yol (telefon algoritması,
// FÖY services/tefasDogrudan.js birebir kopyası). Salt okuma.
import { gunlukFonListesi, tefasListe, trGunAnahtari, oncekiIsGunu, _listeOnbellegiSifirla, _istekAraliginiAyarla, _kuyruguSifirla } from './app/services/tefasDogrudan.js';
const GIST = 'https://gist.githubusercontent.com/horcun/a507936dc7a68ae1f9e49c5e4c7e2190/raw/';
const gist = async (f) => (await fetch(GIST + f + '?t=' + Date.now())).json();
const t0 = Date.now();
const [gYat, gEmk] = await Promise.all([gist('foy-fonlar.json'), gist('foy-emeklilik.json')]);
console.log(`Gist: YAT ${gYat.length} · EMK ${gEmk.length} (okuma ${new Date().toISOString()})`);

// Ağ sayacı (yeni yol): istek sayısı, bayt, süre
let istek = 0, bayt = 0; const durum = [];
const sayacli = async (u, o) => { istek++; const r = await fetch(u, o); const c = r.clone(); try { bayt += (await c.arrayBuffer()).byteLength; } catch {} durum.push(r.status); return r; };
for (const [ad, onceki] of [['soğuk açılış (önceki liste yok)', null]]) {
  istek = 0; bayt = 0; durum.length = 0; _listeOnbellegiSifirla();
  const t = Date.now();
  const yeni = await gunlukFonListesi({ nowMs: Date.now(), onceki, fetchFn: sayacli });
  console.log(`\n=== ${ad}: ${((Date.now() - t) / 1000).toFixed(1)} sn · ${istek} istek · ${(bayt / 1024).toFixed(0)} KB · durumlar ${durum.join(',')}`);
  if (!yeni) { console.log('  YENİ YOL null döndü'); continue; }
  console.log(`  yeni: YAT ${yeni.yat.length} · EMK ${yeni.emk ? yeni.emk.length : 'null'}`);
  globalThis['yeni_' + (onceki ? 'sicak' : 'soguk')] = yeni;
}

// Sınıflandırma için tarihli TEFAS fiyatları (bugün + 4 iş günü geri) — 429'a takılmamak için 15 sn arayla
await new Promise((r) => setTimeout(r, 30000)); _kuyruguSifirla(); _istekAraliginiAyarla(15000);
const bugun = trGunAnahtari(Date.now());
const gunler = [bugun]; for (let i = 0; i < 4; i++) gunler.push(oncekiIsGunu(gunler[gunler.length - 1]));
const tarihli = { YAT: {}, EMK: {} };
for (const tip of ['YAT', 'EMK']) for (const g of gunler) {
  const l = await tefasListe(tip, g, {});
  for (const s of l || []) (tarihli[tip][s[0]] ||= {})[g] = s[2];
  console.log(`  TEFAS ${tip} ${g}: ${l ? l.length : 'HATA'} fon`);
}
const gunu = (tip, kod, f) => Object.entries(tarihli[tip][kod] || {}).filter(([, v]) => Math.abs(v - f) < 1e-9).map(([g]) => g).sort().pop() || '?';

for (const mod of ['soguk']) {
  const yeni = globalThis['yeni_' + mod]; if (!yeni) continue;
  for (const [tip, eski, yl] of [['YAT', gYat, yeni.yat], ['EMK', gEmk, yeni.emk || []]]) {
    const E = new Map(eski.map((s) => [s[0], s])), Y = new Map(yl.map((s) => [s[0], s]));
    const sinif = { esit: 0, ad_farkli: [], yeni_daha_taze: [], eski_daha_taze: [], aciklanamayan: [], yalniz_eski: [], yalniz_yeni: [] };
    for (const [k, e] of E) {
      const y = Y.get(k);
      if (!y) { sinif.yalniz_eski.push(`${k}(${gunu(tip, k, e[2])})`); continue; }
      if (y[1] !== e[1]) sinif.ad_farkli.push(k);
      if (Math.abs(y[2] - e[2]) < 1e-9) { sinif.esit++; continue; }
      const gy = gunu(tip, k, y[2]), ge = gunu(tip, k, e[2]);
      const s = `${k} eski ${e[2]}(${ge}) yeni ${y[2]}(${gy})`;
      if (gy !== '?' && ge !== '?' && gy > ge) sinif.yeni_daha_taze.push(s);
      else if (gy !== '?' && ge !== '?' && ge > gy) sinif.eski_daha_taze.push(s);
      else sinif.aciklanamayan.push(s);
    }
    for (const [k, y] of Y) if (!E.has(k)) sinif.yalniz_yeni.push(`${k}(${gunu(tip, k, y[2])})`);
    console.log(`\n### ${mod} · ${tip}: eski ${E.size} · yeni ${Y.size} · fiyat eşit ${sinif.esit}`);
    for (const [ad, v] of Object.entries(sinif)) if (Array.isArray(v)) console.log(`  ${ad}: ${v.length}${v.length ? ' · ' + v.slice(0, 25).join(' | ') : ''}`);
  }
}
console.log(`\ntoplam süre ${((Date.now() - t0) / 1000).toFixed(0)} sn`);
