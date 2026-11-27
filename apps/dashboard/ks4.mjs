import { chromium } from 'playwright';
const b = await chromium.launch();
const p = await b.newPage();
await p.goto('http://localhost:5173', { waitUntil: 'networkidle' });
await p.waitForTimeout(2000);
// click Growth Loops nav
const nav = p.locator('text=Growth Loops').first();
console.log('nav count:', await nav.count());
await nav.click(); await p.waitForTimeout(2000);
const body = await p.textContent('body');
console.log('select project msg:', body.includes('Select a project'));
console.log('has Growth Loops heading:', body.includes('Growth Loops'));
console.log('snippet:', body.replace(/\s+/g,' ').slice(0,400));
await b.close();
