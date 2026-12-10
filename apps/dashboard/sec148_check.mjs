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
await page.locator("button", { hasText: /^Workflows & Reports$/ }).first().click();
await page.waitForTimeout(2500);

let body = await page.locator("body").innerText();
const checks = {
  autonomyCard: /Autonomy level/i.test(body),
  levelButtons: /pre-authorized/i.test(body),
  suggestBtn: /Suggest next operation/i.test(body),
  approvalsCard: /Pending approvals/i.test(body),
  workflowsCard: /Defensive workflows/i.test(body),
  reportsCard: /Security reports/i.test(body),
  workflowRows: /stage148-acceptance|cancel-check|approval-gate/i.test(body),
};

// expand first workflow row
const wfBtn = page.locator("button", { hasText: /stage148-acceptance-r2|stage148-acceptance/ }).first();
if (await wfBtn.count()) {
  await wfBtn.click();
  await page.waitForTimeout(1500);
  body = await page.locator("body").innerText();
  checks.stepList = /Asset discovery|Config assessment|report/i.test(body);
  checks.stepStatuses = /completed|partial|blocked/i.test(body);
}

// expand first report row (nth(0) is the step-selector button)
const repBtn = page.locator("button", { hasText: /by default/ }).first();
if (await repBtn.count()) {
  await repBtn.click();
  await page.waitForTimeout(1500);
  body = await page.locator("body").innerText();
  checks.reportDetail = /Export \.md/.test(body);
  checks.reportSections = /Limitations|Verified|Potential|Risk priorities/i.test(body);
}

console.log(JSON.stringify({ checks, jsErrors: errors, consoleErrors: logs.filter((l) => !l.includes("404")) }, null, 2));
await browser.close();
