import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots");
mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errs = [];
page.on("pageerror", (e) => errs.push(String(e)));
page.on("console", (m) => { if (m.type() === "error") errs.push(m.text()); });
await page.goto("http://localhost:5173");
await page.waitForTimeout(1500);

// Learnings section interaction
await page.getByLabel("Learnings", { exact: true }).first().click();
await page.waitForTimeout(1500);
const newBtn = page.getByRole("button", { name: /new learning|add learning|create/i }).first();
console.log("learnings new-button:", await newBtn.count() ? await newBtn.innerText() : "none");
if (await newBtn.count()) {
  await newBtn.click();
  await page.waitForTimeout(800);
  await page.screenshot({ path: join(OUT, "release-learnings-form.png") });
  // try submit empty to check validation
  const submit = page.getByRole("button", { name: /save|create|submit|add/i }).last();
  if (await submit.count()) { await submit.click(); await page.waitForTimeout(800); }
  await page.screenshot({ path: join(OUT, "release-learnings-after.png") });
  const body = await page.locator("body").innerText();
  console.log("validation msg present:", /required|error|invalid/i.test(body));
}

// Admin + Settings interaction check
for (const sec of ["Admin", "Settings"]) {
  await page.getByLabel(sec, { exact: true }).first().click();
  await page.waitForTimeout(1500);
  const btns = await page.locator("main button, [role=main] button").allInnerTexts().catch(() => []);
  console.log(sec, "buttons:", JSON.stringify(btns.filter(Boolean).slice(0, 8)));
  await page.screenshot({ path: join(OUT, `release-${sec.toLowerCase()}.png`) });
}
console.log("errors:", errs.length ? errs.slice(0, 5) : "none");
await browser.close();
