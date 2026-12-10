import { chromium } from "playwright";

const BASE = "http://localhost:5173";
const errors = [];
const logs = [];

const browser = await chromium.launch();
const page = await browser.newPage();
page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
page.on("console", (m) => {
  if (m.type() === "error") logs.push(`console.error: ${m.text()}`);
});

await page.goto(BASE, { waitUntil: "networkidle", timeout: 30000 });
await page.waitForTimeout(1500);

const sel = page.locator("select[aria-label='Project']");
if (await sel.count()) {
  const opt = await sel.locator("option", { hasText: /sec142-verify/i }).getAttribute("value").catch(() => null);
  if (opt) { await sel.selectOption(opt); await page.waitForTimeout(1500); }
}

await page.locator(".nav-link", { hasText: "Security" }).first().click();
await page.waitForTimeout(1500);
await page.locator("button", { hasText: /Risk & Remediation/ }).first().click();
await page.waitForTimeout(2500);

let body = await page.locator("body").innerText();
const checks = {
  riskTabVisible: body.includes("Remediation Queue") && body.includes("Asset Risk"),
  openItems: body.includes("Open items"),
  topRisk: body.includes("Top risk items"),
  scoreVersion: /scoring risk-v\d/.test(body),
  byBand: /Critical|High|Medium|Low/.test(body),
};

// Remediation Queue sub-tab
await page.locator("button", { hasText: /^Remediation Queue$/ }).first().click();
await page.waitForTimeout(2000);
body = await page.locator("body").innerText();
checks.queueItems = /CVE-|tls\.|http\.|email\.|dns\.|exposure\.|web\./.test(body);
checks.queueRow = /open|in_progress|accepted/.test(body);

// expand first item detail
const firstRow = page.locator("button", { hasText: /CVE-|tls\.|http\./ }).first();
if (await firstRow.count()) {
  await firstRow.click();
  await page.waitForTimeout(1200);
  body = await page.locator("body").innerText();
  checks.detailFactors = body.includes("Score factors");
  checks.detailRec = /recommendation|Recommended fix|remediation/i.test(body);
}

// Asset Risk sub-tab
await page.locator("button", { hasText: /^Asset Risk$/ }).first().click();
await page.waitForTimeout(2000);
body = await page.locator("body").innerText();
checks.assetRisk = /example\.com/.test(body);

// Accepted Risks sub-tab
await page.locator("button", { hasText: /^Accepted Risks$/ }).first().click();
await page.waitForTimeout(1500);
body = await page.locator("body").innerText();
checks.registerView = /accepted|register|risk/i.test(body);

console.log(JSON.stringify({ checks, jsErrors: errors, consoleErrors: logs.filter((l) => !l.includes("404")) }, null, 2));
await browser.close();
