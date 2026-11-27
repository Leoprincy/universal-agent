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
// Intelligence console — show failed run
await page.getByLabel("Intelligence", { exact: true }).first().click();
await page.waitForTimeout(1500);
const sel = page.locator("select[aria-label='Project'], select").first();
if (await sel.count()) await sel.selectOption({ label: "Release Demo Workspace" });
await page.waitForTimeout(1500);
await page.screenshot({ path: join(OUT, "I1-intel-runs.png") });
const body = await page.locator("body").innerText();
console.log("probe run visible:", body.includes("controlled pre-orchestrator"), "| failed status:", /failed/i.test(body));
// click the failed run for detail
await page.getByText("controlled pre-orchestrator").first().click().catch(() => {});
await page.waitForTimeout(2000);
await page.screenshot({ path: join(OUT, "I2-run-detail.png") });
// Jobs console — show failed job + events
await page.getByLabel("Jobs", { exact: true }).first().click();
await page.waitForTimeout(2000);
await page.screenshot({ path: join(OUT, "I3-jobs.png") });
const jbody = await page.locator("body").innerText();
console.log("job failure visible:", /Invalid payload|validation error/i.test(jbody));
await browser.close();
