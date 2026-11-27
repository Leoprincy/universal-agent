import { chromium } from "playwright";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
await page.goto("http://localhost:5173");
await page.waitForTimeout(1500);
await page.getByLabel("Experiments", { exact: true }).first().click();
await page.waitForTimeout(1200);
const sel = page.locator("select[aria-label='Project'], select").first();
if (await sel.count()) await sel.selectOption({ label: "Release Demo Workspace" });
await page.waitForTimeout(1500);
// click once, then inspect what's inside the expanded area
await page.getByText("Demo guest-checkout experiment").first().click();
await page.waitForTimeout(1500);
const metricVisible = await page.locator("input[placeholder='Metric *']").first().isVisible().catch(() => false);
const evalVisible = await page.getByRole("button", { name: /Run evaluation/i }).first().isVisible().catch(() => false);
const outcomeRecorded = await page.getByText(/checkout_completion/).count();
console.log({ metricVisible, evalVisible, outcomeRecorded });
// list all buttons in expanded region
const btns = await page.locator("button").allInnerTexts();
console.log("buttons:", JSON.stringify(btns.map(b=>b.trim()).filter(b=>/eval|outcome|transition|review|running|completed|record/i.test(b))));
await page.screenshot({ path: "../audit-shots/demo/D17-detail-state.png" });
await browser.close();
