import { chromium } from 'playwright';
const b = await chromium.launch();
const p = await b.newPage();
const apiCalls=[];
p.on('response', r=>{if(r.url().includes('growth-killswitch'))apiCalls.push(`${r.request().method()} ${r.status()}`)});
await p.goto('http://localhost:5173', { waitUntil: 'domcontentloaded' });
await p.waitForTimeout(4000);
await p.locator('text=Growth Loops').first().click();
await p.waitForTimeout(3000);
// initial state
let main = await p.evaluate(()=>document.querySelector('main')?.innerText||'');
console.log('INIT has suspend:', main.includes('suspend growth'), '| resume:', main.includes('resume growth'));
// click suspend
await p.locator('button:has-text("suspend growth")').first().click();
await p.waitForTimeout(2000);
main = await p.evaluate(()=>document.querySelector('main')?.innerText||'');
console.log('AFTER SUSPEND has resume:', main.includes('resume growth'));
// refresh
await p.reload({waitUntil:'domcontentloaded'}); await p.waitForTimeout(4000);
await p.locator('text=Growth Loops').first().click(); await p.waitForTimeout(3000);
main = await p.evaluate(()=>document.querySelector('main')?.innerText||'');
console.log('AFTER REFRESH has resume:', main.includes('resume growth'));
// resume
await p.locator('button:has-text("resume growth")').first().click();
await p.waitForTimeout(2000);
main = await p.evaluate(()=>document.querySelector('main')?.innerText||'');
console.log('AFTER RESUME has suspend:', main.includes('suspend growth'));
await p.reload({waitUntil:'domcontentloaded'}); await p.waitForTimeout(4000);
await p.locator('text=Growth Loops').first().click(); await p.waitForTimeout(3000);
main = await p.evaluate(()=>document.querySelector('main')?.innerText||'');
console.log('FINAL has suspend:', main.includes('suspend growth'));
console.log('API CALLS:', apiCalls);
await b.close();
