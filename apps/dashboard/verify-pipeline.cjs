const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });

  await page.goto('http://localhost:5173/', { waitUntil: 'networkidle' });
  await page.click('text=Pipeline');
  await page.waitForTimeout(2500);

  const body = await page.textContent('body');
  console.log('has heading:', body.includes('Intelligence Pipeline'));
  console.log('run rows:', await page.locator('text=/pipeline run|completed|partially/').count());

  // expand first run
  const firstRow = page.locator('button').filter({ hasText: /c1a797c1|c4e7183a|completed/ }).first();
  await firstRow.click();
  await page.waitForTimeout(1200);
  const detail = await page.textContent('body');
  console.log('has steps:', detail.includes('Opportunity discovery'));
  console.log('has monitoring:', /monitoring|learning/i.test(detail));
  console.log('step count text:', (detail.match(/\d+\/\d+ steps/g) || []).slice(0, 3));

  // expand a step row
  const stepBtn = page.locator('button').filter({ hasText: 'Prioritization' }).first();
  if (await stepBtn.count()) {
    await stepBtn.click();
    await page.waitForTimeout(600);
    const d2 = await page.textContent('body');
    console.log('step detail shows stats:', /decision counts|opportunities decided|sub-run/i.test(d2));
  }

  // project switch
  const sel = page.locator('select[aria-label="Project"]');
  if (await sel.count()) {
    const opts = await sel.locator('option').allTextContents();
    const li = opts.findIndex((o) => /ledgerly/i.test(o));
    if (li >= 0) {
      await sel.selectOption({ index: li });
      await page.waitForTimeout(2000);
      const b3 = await page.textContent('body');
      console.log('ledgerly run visible:', /c4e7183a/.test(b3));
    }
  }
  console.log('JS errors:', errors.length ? errors.slice(0, 5) : 'none');
  await browser.close();
})().catch((e) => { console.error('FATAL', e); process.exit(1); });
