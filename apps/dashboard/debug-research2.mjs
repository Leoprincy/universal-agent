import { chromium } from "playwright";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on("response", (r) => { if (r.url().includes("/research") || r.status() >= 400) console.log("HTTP", r.status(), r.url().slice(-60)); });
page.on("pageerror", (e) => console.log("PAGEERR:", String(e).slice(0,200)));
await page.goto("http://localhost:5173");
await page.waitForTimeout(1500);
await page.getByLabel("Research Vault", { exact: true }).first().click();
await page.waitForTimeout(1200);
await page.locator("select[aria-label='Project']").selectOption({ label: "Release Demo Workspace" });
await page.waitForTimeout(800);
await page.getByRole("button", { name: /Add Evidence|Add First Evidence/i }).first().click();
await page.waitForTimeout(800);
const modal = page.locator(".modal-backdrop, .modal-overlay, [role=dialog]").last();
await modal.locator("input[placeholder*='Student survey']").fill("Demo: users abandon onboarding at payment step");
await modal.locator("select[aria-label='Source type']").selectOption({ index: 1 });
await modal.locator("textarea[placeholder*='Factual statement']").fill("Observed 4 of 10 demo interviews cited payment friction.");
await page.screenshot({ path: "../audit-shots/demo/dbg-form.png" });
await page.getByRole("button", { name: "Save Record" }).click();
await page.waitForTimeout(3000);
await page.screenshot({ path: "../audit-shots/demo/dbg-after.png" });
const modalVisible = await page.locator(".modal-backdrop, .modal-overlay").first().isVisible().catch(() => false);
console.log("modal still open:", modalVisible);
if (modalVisible) {
  const errText = await page.locator(".modal-backdrop, .modal-overlay").first().innerText().catch(() => "");
  console.log("modal text tail:", errText.slice(-400));
}
await browser.close();
