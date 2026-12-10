import { chromium } from "playwright";
const browser = await chromium.launch();
const page = await browser.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
await page.goto("http://localhost:5173", { waitUntil: "networkidle", timeout: 30000 });
await page.waitForTimeout(1500);
const sel = page.locator("select[aria-label='Project']");
const opt = await sel.locator("option", { hasText: /sec142-verify/i }).getAttribute("value");
await sel.selectOption(opt); await page.waitForTimeout(1200);
await page.locator(".nav-link", { hasText: "Security" }).first().click();
await page.waitForTimeout(1200);
await page.locator("button", { hasText: /Config Assessment/ }).first().click();
await page.waitForTimeout(800);
await page.locator("button", { hasText: /^Runs$/ }).first().click();
await page.waitForTimeout(2500);
const body = await page.locator("body").innerText();
const i = body.indexOf("New assessment");
console.log(JSON.stringify({
  snippet: body.slice(Math.max(0,i-50), i+900),
  hasCompleted: /completed/.test(body), hasAssets: /assets/.test(body),
  jsErrors: errors,
}, null, 2));
await browser.close();
