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
await page.locator("button", { hasText: /^Monitoring$/ }).first().click();
await page.waitForTimeout(2500);

let body = await page.locator("body").innerText();
const checks = {
  monitorTab: body.includes("OVERVIEW") || body.includes("Overview"),
  runNowBtn: body.includes("Run monitor now"),
  monitorVersion: /monitor-v1/.test(body),
  lastRun: /LAST RUN|Last run/.test(body),
  openEvents: /OPEN EVENTS/i.test(body),
};

// Schedules sub-view
await page.locator("button", { hasText: /^Schedules$/ }).first().click();
await page.waitForTimeout(1500);
body = await page.locator("body").innerText();
checks.schedulesView = body.includes("hourly-monitor");
checks.scheduleRow = /3600|next run/i.test(body);

// Runs sub-view
await page.locator("button", { hasText: /^Runs$/ }).first().click();
await page.waitForTimeout(1500);
body = await page.locator("body").innerText();
checks.runsView = /completed|manual/.test(body);

// Events sub-view
await page.locator("button", { hasText: /Events & Alerts/ }).first().click();
await page.waitForTimeout(1500);
body = await page.locator("body").innerText();
checks.eventsView = body.includes("Remediation item reopened");
checks.eventActions = /resolve|acknowledge/i.test(body);

// Incidents sub-view
await page.locator("button", { hasText: /^Incidents$/ }).first().click();
await page.waitForTimeout(1500);
body = await page.locator("body").innerText();
checks.incidentsView = body.includes("OpenSSL CVE-2024-4741");
// open incident detail
const incBtn = page.locator("button", { hasText: /OpenSSL CVE-2024-4741/ }).first();
if (await incBtn.count()) {
  await incBtn.click();
  await page.waitForTimeout(1200);
  body = await page.locator("body").innerText();
  checks.incidentDetail = /TIMELINE|Timeline/.test(body) && /resolution/i.test(body);
}

console.log(JSON.stringify({ checks, jsErrors: errors, consoleErrors: logs.filter((l) => !l.includes("404")) }, null, 2));
await browser.close();
