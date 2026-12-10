import { chromium } from 'playwright';
const b = await chromium.launch();
const p = await b.newPage({ viewport:{width:1400,height:900} });
const pages = ['Admin','Projects','Research Vault','Opportunities','Strategy & Goals','Experiments','Learnings','Jobs','Integrations','Intelligence','Lead Intelligence','CRM','Campaigns','Growth Intel','Growth Loops','Settings'];
for (const pg of pages) {
  const errs=[];
  const h=m=>{if(m.type()==='error')errs.push(m.text().slice(0,90))};
  const pe=e=>errs.push('PE:'+String(e).slice(0,90));
  p.on('console',h); p.on('pageerror',pe);
  await p.goto('http://localhost:5173',{waitUntil:'domcontentloaded'});
  await p.waitForTimeout(2200);
  try { await p.locator(`nav >> text=${pg}`).first().click({timeout:4000}); } catch(e){ errs.push('NAV_FAIL'); }
  await p.waitForTimeout(2500);
  const body = await p.evaluate(()=>document.querySelector('main')?.innerText||'');
  const meaningful = body.replace(/\s+/g,' ').trim().length;
  console.log(`${pg.padEnd(20)} | ${String(meaningful).padStart(5)}ch | errs:${errs.length} ${errs[0]||''}`);
  p.off('console',h); p.off('pageerror',pe);
}
await b.close();
