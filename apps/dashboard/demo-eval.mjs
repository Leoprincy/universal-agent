import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots", "demo");
mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
await page.goto("http://localhost:5173");
await page.waitForTimeout(1500);
await page.getByLabel("Experiments", { exact: true }).first().click();
await page.waitForTimeout(1200);
const sel = page.locator("select[aria-label='Project'], select").first();
if (await sel.count()) await sel.selectOption({ label: "Release Demo Workspace" });
await page.waitForTimeout(1200);
// expand row
for (let i = 0; i < 3; i++) {
  const evalBtn = page.getByRole("button", { name: /Run evaluation/i }).first();
  if (await evalBtn.isVisible().catch(() => false)) break;
  await page.getByText("Demo guest-checkout experiment").first().click();
  await page.waitForTimeout(1200);
}
const evalBtn = page.getByRole("button", { name: /Run evaluation/i }).first();
console.log("eval visible:", await evalBtn.isVisible().catch(() => false));
if (await evalBtn.isVisible().catch(() => false)) {
  await evalBtn.click();
  await page.waitForTimeout(3000);
  await page.screenshot({ path: join(OUT, "D16-eval-done.png") });
  const body = await page.locator("body").innerText();
  console.log("verdict text:", /inconclusive|success|failed|neutral/i.exec(body)?.[0]);
}
await browser.close();
