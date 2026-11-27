import { chromium } from "playwright";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on("console", (m) => { if (m.type() === "error") console.log("CONSOLE-ERR:", m.text().slice(0,150)); });
page.on("pageerror", (e) => console.log("PAGEERR:", String(e).slice(0,200)));
await page.goto("http://localhost:5173");
await page.waitForTimeout(1500);
await page.getByLabel("Research Vault", { exact: true }).first().click();
await page.waitForTimeout(1200);
const sel = page.locator("select[aria-label='Project']");
console.log("project selects:", await sel.count());
if (await sel.count()) { await sel.selectOption({ label: "Release Demo Workspace" }); await page.waitForTimeout(800); }
await page.getByRole("button", { name: /Add Evidence|Add First Evidence/i }).first().click();
await page.waitForTimeout(800);
// dump modal fields
const modal = page.locator(".modal-backdrop, .modal-overlay, [role=dialog]").last();
const inputs = await modal.locator("input, textarea, select").evaluateAll((els) => els.map((e) => ({ tag: e.tagName, type: e.type, ph: e.placeholder, aria: e.getAttribute("aria-label"), req: e.required })));
console.log(JSON.stringify(inputs, null, 1));
await browser.close();
