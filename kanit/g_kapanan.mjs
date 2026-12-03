// (g2) Kapanmış 15 fon: uygulamanın gerçek kodu (tefasDogrudan.js kopyası) TEFAS boş → eski arşiv → kalıcı kopya;
// ikinci okuma arşiv KAPALIYKEN kopyadan birebir aynı mı? Salt okuma (kopya bellekte).
import fs from 'node:fs';
import { fonGecmisi, kapanmisFonDeposunuBagla, _gecmisOnbellegiSifirla, _kuyruguSifirla } from './app/services/tefasDogrudan.js';
const KOD = ['HNC','GSO','TNR','ZCH','ZKK','HPC','IZV','TNA','ZCF','DMR','GO2','ZNF','GO3','ZSK','ZFZ'];
let depo = null;
kapanmisFonDeposunuBagla({ oku: async () => depo, yaz: async (o) => { depo = JSON.parse(JSON.stringify(o)); } });
let esit = 0, arsivAyni = 0;
for (const k of KOD) {
  _gecmisOnbellegiSifirla(); _kuyruguSifirla();
  const r1 = await fonGecmisi(k, { baslangicMs: Date.now() - 200 * 86400000 });
  const arsiv = JSON.parse(fs.readFileSync(`gecmis/${k}.json`, 'utf8')).daily;
  if (r1 && JSON.stringify(Object.fromEntries(Object.entries(arsiv).filter(([, v]) => v > 0))) === JSON.stringify(r1)) arsivAyni++;
  // Arşiv kapalı (404) varsayımıyla ikinci okuma — yalnız kalıcı kopya
  _gecmisOnbellegiSifirla(); _kuyruguSifirla();
  const kapali = async (url, init) => String(url).includes('githubusercontent') ? { ok: false, status: 404, json: async () => null } : fetch(url, init);
  const r2 = await fonGecmisi(k, { baslangicMs: Date.now() - 200 * 86400000, fetchFn: kapali });
  const ayni = r1 && r2 && JSON.stringify(r1) === JSON.stringify(r2);
  esit += ayni ? 1 : 0;
  console.log(`${k}: arşivden ${r1 ? Object.keys(r1).length : 0} gün · arşiv kapalıyken kopyadan ${r2 ? Object.keys(r2).length : 0} gün · ${ayni ? 'AYNI' : 'FARK'}`);
  await new Promise((r) => setTimeout(r, 2500));
}
console.log(`ÖZET (g2): ${KOD.length} kapanmış fon · arşivle birebir ${arsivAyni} · arşiv kapalıyken kopyadan aynı ${esit}`);
