import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots", "demo");
mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errs = [];
page.on("pageerror", (e) => errs.push(String(e)));
await page.goto("http://localhost:5173");
await page.waitForTimeout(1500);
await page.getByLabel("Experiments", { exact: true }).first().click();
await page.waitForTimeout(1200);
const sel = page.locator("select[aria-label='Project'], select").first();
if (await sel.count()) await sel.selectOption({ label: "Release Demo Workspace" });
await page.waitForTimeout(1200);
// create experiment #2
await page.getByRole("button", { name: /New experiment/i }).click();
await page.waitForTimeout(600);
await page.locator("input[placeholder='Name *']").fill("Demo eval-path experiment");
await page.locator("input[placeholder='Hypothesis']").fill("Eval while running");
await page.locator("input[placeholder='Success metric name']").fill("checkout_completion");
await page.locator("input[placeholder='Threshold']").fill("0.10");
await page.getByRole("button", { name: "Create", exact: true }).last().click();
await page.waitForTimeout(2000);
await page.screenshot({ path: join(OUT, "D18-exp2-created.png") });
// expand + transition to running
await page.getByText("Demo eval-path experiment").first().click();
await page.waitForTimeout(1200);
for (const label of ["Submit for review", "Start running"]) {
  const btn = page.getByRole("button", { name: new RegExp(label, "i") }).first();
  if (await btn.isVisible().catch(() => false)) { await btn.click(); await page.waitForTimeout(1500); }
}
await page.screenshot({ path: join(OUT, "D19-exp2-running.png") });
// outcome + evaluate while running
const metric = page.locator("input[placeholder='Metric *']").first();
if (await metric.isVisible().catch(() => false)) {
  await metric.fill("checkout_completion");
  await page.locator("input[placeholder='Value *']").first().fill("0.25");
  await page.locator("input[placeholder='Sample size']").first().fill("80");
  await page.getByRole("button", { name: /Record outcome/i }).first().click();
  await page.waitForTimeout(2000);
}
const evalBtn = page.getByRole("button", { name: /Run evaluation/i }).first();
console.log("eval visible while running:", await evalBtn.isVisible().catch(() => false));
if (await evalBtn.isVisible().catch(() => false)) {
  await evalBtn.click();
  await page.waitForTimeout(3000);
  await page.screenshot({ path: join(OUT, "D20-eval-result.png") });
  const body = await page.locator("body").innerText();
  const m = body.match(/inconclusive|success|failed|neutral|promising/i);
  console.log("verdict:", m ? m[0] : "not found");
}
console.log("errors:", errs.length ? errs : "none");
await browser.close();
