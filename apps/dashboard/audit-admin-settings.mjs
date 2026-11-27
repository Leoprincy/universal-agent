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
for (const sec of ["Admin", "Settings"]) {
  await page.getByLabel(sec, { exact: true }).first().click();
  await page.waitForTimeout(1800);
  const btns = await page.locator("button").allInnerTexts().catch(() => []);
  console.log(sec, "| buttons:", JSON.stringify(btns.map(b=>b.trim()).filter(Boolean).slice(0,10)));
  const links = await page.locator("a").allInnerTexts().catch(() => []);
  console.log(sec, "| links:", JSON.stringify(links.map(b=>b.trim()).filter(Boolean).slice(0,10)));
  await page.screenshot({ path: join(OUT, `release-${sec.toLowerCase()}.png`) });
}
console.log("errors:", errs.length ? errs.slice(0, 5) : "none");
await browser.close();
