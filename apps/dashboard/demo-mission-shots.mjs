// Capture UI evidence for the completed Frenvi mission.
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots", "mission");
mkdirSync(OUT, { recursive: true });
const BASE = "http://localhost:5173";
const shot = (page, n) => page.screenshot({ path: join(OUT, `${n}.png`), fullPage: false });
const log = (...a) => console.log("[shots]", ...a);

const browser = await chromium.launch();
const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();

await page.goto(BASE, { waitUntil: "networkidle" });
await page.getByLabel("Intelligence", { exact: true }).first().click()
  .catch(() => page.getByText("Intelligence", { exact: true }).first().click());
await page.waitForTimeout(2000);
// Select the Frenvi project in the console picker.
const picker = page.locator("select[aria-label='Project']");
if (await picker.count()) {
  const opts = await picker.locator("option").allInnerTexts();
  const idx = opts.findIndex((o) => /frenvi/i.test(o));
  if (idx >= 0) { await picker.selectOption({ index: idx }); await page.waitForTimeout(1500); }
}
await shot(page, "10-intelligence-runs");

// Expand the succeeded mission run
const runBtn = page.locator("button", { hasText: "go-to-market opportunities for Frenvi" }).first();
await runBtn.click();
await page.waitForTimeout(2500);
await shot(page, "11-run-detail-steps-findings");

// Opportunities board
await page.getByLabel("Opportunities", { exact: true }).first().click()
  .catch(() => page.getByText("Opportunities", { exact: true }).first().click());
await page.waitForTimeout(2000);
await shot(page, "12-opportunities-board");

// Open the top-scored opportunity drawer
const card = page.locator("text=Leverage Local Facebook Groups").first();
await card.click().catch(() => {});
await page.waitForTimeout(1500);
await shot(page, "13-opportunity-drawer-score");

log("done");
await browser.close();
