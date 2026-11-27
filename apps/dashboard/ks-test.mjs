import { chromium } from 'playwright';
const b = await chromium.launch();
const p = await b.newPage();
await p.goto('http://localhost:5173', { waitUntil: 'networkidle' });
// navigate to Growth Loops
await p.click('text=Growth Loops');
await p.waitForTimeout(1500);
const body = await p.textContent('body');
console.log('has suspend/resume:', /suspend growth|resume growth/.test(body));
console.log('has env warning:', /env kill-switch/.test(body));
// click suspend if present
const btn = p.locator('button:has-text("suspend growth")');
if (await btn.count()) {
  await btn.click(); await p.waitForTimeout(1200);
  const after = await p.textContent('body');
  console.log('after suspend shows resume:', /resume growth/.test(after));
  // resume
  await p.locator('button:has-text("resume growth")').click();
  await p.waitForTimeout(1200);
  const final = await p.textContent('body');
  console.log('after resume shows suspend:', /suspend growth/.test(final));
} else {
  console.log('NO TOGGLE FOUND — page may need project selection');
}
await b.close();
