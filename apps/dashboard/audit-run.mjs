// Temporary live-audit driver — not part of the test suite.
// Visits every dashboard section, captures screenshots + console/network errors.
import { chromium } from "playwright";
import { mkdirSync, writeFileSync } from "node:fs";

const BASE = process.env.AUDIT_BASE ?? "http://localhost:5173";
const OUT = new URL("../audit-shots/", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
mkdirSync(OUT, { recursive: true });

const SECTIONS = [
  "Admin", "Projects", "Research Vault", "Opportunities",
  "Strategy & Goals", "Experiments", "Learnings", "Jobs",
  "Integrations", "Intelligence", "Settings",
];

const report = {};
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });

const consoleErrors = [];
const pageErrors = [];
const failedRequests = [];
page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
page.on("pageerror", (e) => pageErrors.push(String(e)));
page.on("requestfailed", (r) => failedRequests.push(`${r.method()} ${r.url()} :: ${r.failure()?.errorText}`));
page.on("response", (r) => { if (r.status() >= 400) failedRequests.push(`${r.request().method()} ${r.url()} :: HTTP ${r.status()}`); });

await page.goto(BASE, { waitUntil: "networkidle", timeout: 30000 });
await page.screenshot({ path: `${OUT}00-initial.png`, fullPage: false });

for (const label of SECTIONS) {
  const before = { c: consoleErrors.length, p: pageErrors.length, f: failedRequests.length };
  try {
    await page.getByLabel(label, { exact: true }).first().click({ timeout: 8000 });
    await page.waitForTimeout(1800);
    const slug = label.toLowerCase().replace(/[^a-z]+/g, "-");
    await page.screenshot({ path: `${OUT}section-${slug}.png`, fullPage: true });
    const bodyText = (await page.locator("body").innerText()).slice(0, 400).replace(/\s+/g, " ");
    report[label] = {
      ok: true,
      consoleErrors: consoleErrors.slice(before.c),
      pageErrors: pageErrors.slice(before.p),
      failedRequests: failedRequests.slice(before.f),
      snippet: bodyText,
    };
  } catch (e) {
    report[label] = { ok: false, error: String(e).slice(0, 300) };
  }
}

writeFileSync(`${OUT}report.json`, JSON.stringify(report, null, 2));
console.log(JSON.stringify(Object.fromEntries(Object.entries(report).map(([k, v]) => [k, { ok: v.ok, err: v.error, cerr: v.consoleErrors?.length, ferr: v.failedRequests?.length }])), null, 1));
await browser.close();
