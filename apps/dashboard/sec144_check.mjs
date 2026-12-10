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

// select sec142-verify project
const sel = page.locator("select[aria-label='Project']");
if (await sel.count()) {
  const opt = await sel.locator("option", { hasText: /sec142-verify/i }).getAttribute("value").catch(() => null);
  if (opt) { await sel.selectOption(opt); await page.waitForTimeout(1500); }
}

// navigate to Security
await page.locator(".nav-link", { hasText: "Security" }).first().click();
await page.waitForTimeout(1500);

// click Config Assessment tab
await page.locator("button", { hasText: /Config Assessment/ }).first().click();
await page.waitForTimeout(2000);

let body = await page.locator("body").innerText();
const checks = {
  configTabVisible: body.includes("Posture") && body.includes("Findings") && body.includes("Checks"),
  postureView: /example\.com|www\.example\.com/.test(body),
};

// Findings sub-tab
await page.locator("button", { hasText: /^Findings$/ }).first().click();
await page.waitForTimeout(2000);
body = await page.locator("body").innerText();
checks.findingsView = /tls\.certificate|http\.security_headers|failed|warning/.test(body);
checks.findingDetail = body.includes("TLS certificate") || body.includes("security headers");

// Runs sub-tab
await page.locator("button", { hasText: /^Runs$/ }).first().click();
await page.waitForTimeout(1500);
body = await page.locator("body").innerText();
checks.runsView = /completed|authorized/.test(body) && /assets/.test(body);
checks.newAssessmentBtn = body.includes("New assessment");
const ri = body.indexOf("New assessment");
console.log("RUNS_SNIPPET:", JSON.stringify(body.slice(Math.max(0, ri - 100), ri + 1200)));

// Checks sub-tab
await page.locator("button", { hasText: /^Checks$/ }).first().click();
await page.waitForTimeout(1500);
body = await page.locator("body").innerText();
checks.checksView = /tls\.certificate|email\.spf|dns\.caa/.test(body);
checks.checkCount = (body.match(/tls\.|http\.|dns\.|email\.|exposure\.|web\./g) || []).length;

console.log(JSON.stringify({ checks, jsErrors: errors, consoleErrors: logs.filter((l) => !l.includes("404")) }, null, 2));
await browser.close();
