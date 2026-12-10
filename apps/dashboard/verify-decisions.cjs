const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });

  await page.goto('http://localhost:5173/', { waitUntil: 'networkidle' });
  // navigate to Decisions
  await page.click('text=Decisions');
  await page.waitForTimeout(2500);

  const body = await page.textContent('body');
  console.log('has heading:', body.includes('Prioritization'));
  console.log('has score:', /score/i.test(body));

  // count decision rows
  const rows = await page.locator('text=escalate review, text=research further, text=pursue, text=run experiment, text=validate further, text=defer, text=reject').count();
  console.log('decision badges found:', rows);

  // expand first row
  const firstBtn = page.locator('button:has-text("score")').first();
  if (await firstBtn.count()) {
    await firstBtn.click();
    await page.waitForTimeout(800);
    const detail = await page.textContent('body');
    console.log('has breakdown:', detail.includes('Score breakdown'));
    console.log('has next action:', detail.includes('next action'));
    console.log('has approve btn:', await page.locator('button:has-text("Approve")').count());
    console.log('has risk factors or prereqs:', /Risk factors|Prerequisites|next action/i.test(detail));
  } else {
    console.log('NO ROWS TO EXPAND');
  }

  // switch project to Ledgerly via select
  const sel = page.locator('select[aria-label="Project"]');
  if (await sel.count()) {
    const opts = await sel.locator('option').allTextContents();
    console.log('projects:', opts.join(' | '));
    const ledgerly = opts.findIndex((o) => /ledgerly/i.test(o));
    if (ledgerly >= 0) {
      await sel.selectOption({ index: ledgerly });
      await page.waitForTimeout(2000);
      const b2 = await page.textContent('body');
      console.log('ledgerly decisions visible:', /research further/i.test(b2));
    }
  }

  console.log('JS errors:', errors.length ? errors.slice(0, 5) : 'none');
  await browser.close();
})().catch((e) => { console.error('FATAL', e); process.exit(1); });
