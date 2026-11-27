import { chromium } from 'playwright';
const b = await chromium.launch();
const p = await b.newPage();
const errs=[], fails=[];
p.on('pageerror', e=>errs.push(String(e).slice(0,150)));
p.on('console', m=>{if(m.type()==='error')errs.push('C:'+m.text().slice(0,150))});
p.on('response', r=>{if(r.status()>=400)fails.push(`${r.status()} ${r.url().slice(0,100)}`)});
await p.goto('http://localhost:5173', { waitUntil: 'domcontentloaded' });
await p.waitForTimeout(4000);
// project selector?
const sel = await p.locator('select').count();
console.log('selects:', sel);
const body1 = await p.evaluate(()=>document.body.innerText.slice(0,500));
console.log('HOME:', JSON.stringify(body1.slice(0,300)));
// click Growth Loops
await p.locator('text=Growth Loops').first().click();
await p.waitForTimeout(3000);
const main = await p.evaluate(()=>{const m=document.querySelector('main');return m?m.innerText:document.body.innerText});
console.log('GROWTHLOOPS:', JSON.stringify(main.slice(0,600)));
console.log('ERRS:', errs.slice(0,5));
console.log('FAILS:', fails.slice(0,8));
await b.close();
