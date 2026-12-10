import { chromium } from 'playwright';
const b = await chromium.launch();
const p = await b.newPage();
const pages = ['Opportunities','Growth Loops','Growth Intel','CRM','Campaigns','Lead Intelligence','Learnings','Jobs','Experiments','Research Vault','Strategy & Goals','Admin','Settings'];
for (const pg of pages) {
  const errs=[];
  const h = m=>{if(m.type()==='error')errs.push(m.text().slice(0,100))};
  p.on('console', h); p.on('pageerror', e=>errs.push('PE:'+String(e).slice(0,100)));
  await p.goto('http://localhost:5173',{waitUntil:'domcontentloaded'});
  await p.waitForTimeout(2500);
  try { await p.locator(`text=${pg}`).first().click({timeout:5000}); } catch {}
  await p.waitForTimeout(2500);
  const body = await p.evaluate(()=>document.querySelector('main')?.innerText||'');
  console.log(`${pg}: ${body.length}ch | errs:${errs.length} | ${errs[0]||''}`);
  p.off('console',h);
}
await b.close();
