// (h) Yahoo meta yedeği, uygulamanın gerçek fetchStockPrice'ı (dal claude/yahoo-meta-yedek), 48 hisse, seans içi.
import { fetchStockPrice } from './app/services/prices.js';
const H = ['TUPRS','THYAO','GARAN','AKBNK','YKBNK','ISCTR','HALKB','VAKBN','TCELL','BIMAS','MGROS','SAHOL','KCHOL','SISE','EREGL',
 'PETKM','PGSUS','ULKER','TAVHL','TOASO','FROTO','DOHOL','ASELS','TRALT','TRMET','EKGYO','NTHOL','CIMSA','AKCNS','LOGO','KRDMD',
 'ISDMR','TRENJ','ENJSA','AGHOL','ODAS','GESAN','HEKTS','MAVI','SASA','TSKB','KLNMA','OTKAR','VESBE','VESTL','ARCLK','SELEC','MPARK'];
const tr = new Date(Date.now() + 3 * 3600000); const g = (d) => `${String(d.getUTCDate()).padStart(2,'0')}-${String(d.getUTCMonth()+1).padStart(2,'0')}-${d.getUTCFullYear()}`;
let dogru = 0, tarihYok = 0, yanlis = 0; const ornek = [];
for (const h of H) {
  const r = await fetchStockPrice(h, 'BIST');
  const i = await (await fetch(`https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/HisseTekil?hisse=${h}&startdate=${g(new Date(tr - 12 * 864e5))}&enddate=${g(tr)}`, { headers: { 'User-Agent': 'Mozilla/5.0' } })).json();
  const resmi = Object.fromEntries((i.value || []).map((x) => { const t = x.HGDG_TARIH; return [`${t.slice(6,10)}-${t.slice(3,5)}-${t.slice(0,2)}`, x.HG_KAPANIS]; }));
  const beklenen = r?.previousCloseSessionDate;
  if (!r || !beklenen) { tarihYok++; continue; }
  if (resmi[beklenen] && Math.abs(r.previousCloseOriginal - resmi[beklenen]) / resmi[beklenen] <= 0.003) dogru++;
  else { yanlis++; ornek.push(`${h} ${beklenen} uygulama ${r.previousCloseOriginal} resmî ${resmi[beklenen]}`); }
  if (h === 'THYAO') console.log('THYAO:', JSON.stringify(r));
  await new Promise((s) => setTimeout(s, 300));
}
console.log(`ÖZET (h) ${new Date().toISOString()}: ${H.length} hisse · önceki kapanış tarihli ve resmîyle aynı ${dogru} · tarihsiz (gizli) ${tarihYok} · YANLIŞ ${yanlis} ${ornek.slice(0, 10).join(' | ')}`);
