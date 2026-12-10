import { chromium } from 'playwright';
const b = await chromium.launch();
const p = await b.newPage({ viewport: { width: 1400, height: 900 } });
const errs=[], fails=[];
p.on('pageerror', e=>errs.push('PAGEERR:'+String(e).slice(0,150)));
p.on('console', m=>{if(m.type()==='error')errs.push('C:'+m.text().slice(0,150))});
p.on('response', r=>{if(r.status()>=400)fails.push(`${r.status()} ${r.url().slice(-60)}`)});
await p.goto('http://localhost:5173', { waitUntil: 'domcontentloaded' });
await p.waitForTimeout(5000);
// sidebar projects
const side = await p.evaluate(()=>{
  const el = document.querySelector('aside, nav, [class*=sidebar]');
  return el ? el.innerText.slice(0,600) : 'NO SIDEBAR';
});
console.log('SIDEBAR:', JSON.stringify(side.slice(0,400)));
// project names visible?
console.log('has Frenvi/Ledgerly:', /frenvi|ledgerly/i.test(side));
console.log('ERRS:', errs.slice(0,6));
console.log('HTTP FAILS:', fails.slice(0,8));
await p.screenshot({ path: 'visual-check.png', fullPage: false });
await b.close();
