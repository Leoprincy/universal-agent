import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const OUT = join(dirname(fileURLToPath(import.meta.url)), "workspace-shots");
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1600, height: 950 } });
await page.goto("http://localhost:8080", { waitUntil: "networkidle" });
const frenvi = page.locator("text=Frenvi").first();
if (await frenvi.count()) { await frenvi.click(); await page.waitForTimeout(800); }
await page.getByText("Workspace", { exact: true }).first().click();
await page.waitForTimeout(1200);

const input = page.locator('input[placeholder*="Ask UGA"]');
const sendBtn = page.getByRole("button", { name: "Send" });
const waitIdle = () => page.waitForFunction(
  () => !document.body.textContent?.includes("Working…"), { timeout: 30000 })
  .catch(() => console.log("timeout"));

for (const [req, name] of [
  ["read sample_prospects.csv", "09-file-read-fixed"],
  ["read does_not_exist.csv", "10-file-error-fixed"],
]) {
  await input.fill(req);
  await sendBtn.click();
  await waitIdle();
  await page.waitForTimeout(600);
  await page.screenshot({ path: join(OUT, `${name}.png`) });
  console.log("shot:", name);
}
await browser.close();
console.log("DONE");
