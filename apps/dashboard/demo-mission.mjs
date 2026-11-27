// UGA Stage-7 live mission: real research run on Frenvi via the actual UI.
// hn_algolia search + ollama model — real providers, no mocks.
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots", "mission");
mkdirSync(OUT, { recursive: true });
const BASE = "http://localhost:5173";
const shot = (page, n) => page.screenshot({ path: join(OUT, `${n}.png`) });
const log = (...a) => console.log("[mission]", ...a);

const browser = await chromium.launch();
const ctx = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  recordVideo: { dir: join(OUT, "video"), size: { width: 1440, height: 900 } },
});
await ctx.tracing.start({ screenshots: true, snapshots: true });
const page = await ctx.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push("PAGEERROR " + e));
page.on("console", (m) => { if (m.type() === "error") errors.push("CONSOLE " + m.text()); });
page.on("response", (r) => { if (r.status() >= 400) errors.push(`HTTP${r.status()} ${r.url()}`); });

await page.goto(BASE, { waitUntil: "networkidle" });
await shot(page, "00-loaded");

// Select Frenvi project in the Intelligence console project picker.
await page.getByLabel("Intelligence", { exact: true }).first().click()
  .catch(async () => {
    // fallback: click nav item containing Intelligence
    await page.getByText("Intelligence", { exact: true }).first().click();
  });
await page.waitForTimeout(1500);
await shot(page, "01-intelligence");

// capabilities banner should show hn_algolia + ollama configured
const capsText = await page.locator("body").innerText();
log("capabilities visible:", /Providers/.test(capsText));

// Switch project to Frenvi (demo) if picker exists
const picker = page.locator("select[aria-label='Project']");
if (await picker.count()) {
  await picker.selectOption({ label: "Frenvi (demo)" }).catch(async () => {
    const opts = await picker.locator("option").allInnerTexts();
    log("project options:", opts.join(" | "));
    const f = opts.findIndex((o) => /frenvi/i.test(o));
    if (f >= 0) await picker.selectOption({ index: f });
  });
  await page.waitForTimeout(1200);
}
await shot(page, "02-frenvi-selected");

// Fill the run form
await page.locator("textarea").first().fill(
  "Identify the highest-potential growth opportunities for Frenvi, a platform " +
  "connecting employers with part-time workers. Focus on employer acquisition " +
  "and underserved segments."
);
// open research parameters
await page.getByText(/Research parameters/).click();
await page.waitForTimeout(400);
await page.getByPlaceholder(/Target audience/).fill("Independent retailers, restaurants, and small service businesses");
await page.getByPlaceholder(/Geography/).fill("United States");
await page.getByPlaceholder(/Market \/ category/).fill("part-time staffing and hourly hiring");
await page.getByPlaceholder(/Competitors/).fill("Indeed, Snagajob, ZipRecruiter, local Facebook groups");
await page.getByPlaceholder(/Constraints/).fill("bootstrapped budget, no paid acquisition initially");
await shot(page, "03-form-filled");

// Submit
await page.getByRole("button", { name: /^Run$/ }).click();
await page.waitForTimeout(2500);
await shot(page, "04-run-submitted");

// Wait for OUR run (identified by objective text) to reach a terminal state.
const runRow = page.locator("button", { hasText: "Identify the highest-potential" }).first();
const deadline = Date.now() + 8 * 60 * 1000;
let status = "";
while (Date.now() < deadline) {
  status = (await runRow.locator(".rounded-full.border").first().innerText().catch(() => "")) || "";
  if (["succeeded", "failed", "cancelled", "timed_out"].includes(status)) break;
  await page.waitForTimeout(5000);
  await page.getByLabel("Refresh intelligence").click().catch(() => {});
}
log("final run status:", status || "(timeout waiting)");
await shot(page, "05-run-finished");

// Expand the newest run to show steps/findings/opportunities
const firstRun = page.locator("button", { hasText: /growth opportunities|part-time|employers/i }).first();
await firstRun.click().catch(() => {});
await page.waitForTimeout(2000);
await shot(page, "06-run-detail");

// Opportunities board
await page.getByLabel("Opportunities", { exact: true }).first().click()
  .catch(() => page.getByText("Opportunities", { exact: true }).first().click());
await page.waitForTimeout(2000);
await shot(page, "07-opportunities-board");

// Open first opportunity drawer to show score breakdown
const card = page.locator(".cursor-pointer", { hasText: /./ }).first();
await card.click().catch(() => {});
await page.waitForTimeout(1500);
await shot(page, "08-opportunity-drawer");

log("console/page errors:", errors.length ? errors.slice(0, 10) : "none");
await ctx.tracing.stop({ path: join(OUT, "trace-mission.zip") });
await browser.close();
