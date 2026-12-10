import { chromium } from "playwright";

const BASE = "http://localhost:5173";
const API = "http://localhost:8000";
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

// find project list & switch to sec-verify
const projBtn = page.locator("button", { hasText: "sec-verify" }).first();
if (await projBtn.count()) {
  await projBtn.click();
  await page.waitForTimeout(800);
} else {
  // project may be selected via in-page select on Security page later
  logs.push("note: sec-verify sidebar button not found (may need select)");
}

// navigate to Security via sidebar nav
await page.locator(".nav-link", { hasText: "Security" }).first().click();
await page.waitForTimeout(2000);

const bodyText = await page.locator("body").innerText();
const checks = {
  securityHeading: bodyText.includes("Security"),
  killswitchBanner: /kill switch|Security engine enabled/i.test(bodyText),
  scopesTab: bodyText.includes("Scopes"),
  auditTab: bodyText.includes("Audit"),
  liveVerifyScope: bodyText.includes("live-verify"),
  warningBanner: /not active|will be blocked/i.test(bodyText),
};

// switch project via the page's project select to Ledgerly then back
const sel = page.locator("select[aria-label='Project']");
if (await sel.count()) {
  const opts = await sel.locator("option").allInnerTexts();
  checks.projectSelectOptions = opts.length;
  const ledgerly = await sel.locator("option", { hasText: /ledgerly/i }).getAttribute("value").catch(() => null);
  if (ledgerly) {
    await sel.selectOption(ledgerly);
    await page.waitForTimeout(1500);
    const t2 = await page.locator("body").innerText();
    checks.ledgerlyNoSecData = !t2.includes("live-verify");
    // back to sec-verify
    const sv = await sel.locator("option", { hasText: /sec-verify/i }).getAttribute("value").catch(() => null);
    if (sv) { await sel.selectOption(sv); await page.waitForTimeout(1200); }
  }
}

// open Assessments tab
await page.locator("button", { hasText: /Assessments/ }).first().click();
await page.waitForTimeout(800);
const t3 = await page.locator("body").innerText();
checks.assessmentRows = /port_scan|vuln_scan|blocked|completed|authorized/.test(t3);

// open Audit tab
await page.locator("button", { hasText: /^Audit/ }).first().click();
await page.waitForTimeout(800);
const t4 = await page.locator("body").innerText();
checks.auditEvents = /scope_created|scope_approved|assessment_/.test(t4);

// API isolation probe from page context
const iso = await page.evaluate(async () => {
  const r = await fetch("http://localhost:8000/api/v1/projects/sec-verify/security/scopes", { headers: {} });
  return r.status;
});
checks.apiReachable = iso === 200;

console.log(JSON.stringify({ checks, jsErrors: errors, consoleErrors: logs.filter(l => !l.includes("404")) }, null, 2));
await browser.close();
