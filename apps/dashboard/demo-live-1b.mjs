// UGA live demonstration — remaining stages: B-research (retry) + H-evidence-linker.
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots", "demo");
mkdirSync(OUT, { recursive: true });
const BASE = "http://localhost:5173";
const PROJ = "Release Demo Workspace";
const shot = (page, n) => page.screenshot({ path: join(OUT, `${n}.png`) });
const log = (...a) => console.log("[demo]", ...a);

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

await page.goto(BASE, { waitUntil: "networkidle" });

// ── B-research (corrected required fields) ──
try {
  await page.getByLabel("Research Vault", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  await page.locator("select[aria-label='Project']").selectOption({ label: PROJ });
  await page.waitForTimeout(1000);
  await shot(page, "B1b-vault");
  await page.getByRole("button", { name: /Add Evidence|Add First Evidence/i }).first().click();
  await page.waitForTimeout(800);
  await page.locator("input[placeholder*='Student survey']").fill("Demo: users abandon onboarding at payment step");
  await page.locator("select[aria-label='Source type']").selectOption("user_interview");
  await page.locator("input[placeholder*='Participant']").fill("Demo interview batch");
  await page.locator("input[placeholder*='Jane Doe'], input[placeholder*='analyst' i]").first().fill("Demo Analyst");
  await page.locator("textarea[placeholder*='Exact words']").fill("\"I closed the app when it asked for card details.\"");
  await page.locator("textarea[placeholder*='Factual statement']").fill("Observed 4 of 10 demo interviews cited payment friction.");
  await shot(page, "B2b-form-filled");
  await page.getByRole("button", { name: "Save Record" }).click();
  await page.waitForTimeout(2500);
  const modalGone = !(await page.locator(".modal-backdrop, .modal-overlay").first().isVisible().catch(() => false));
  log("B research modal closed:", modalGone);
  await shot(page, "B3b-saved");
  const body = await page.locator("body").innerText();
  log("B research visible in vault:", body.includes("payment step"));
} catch (e) { log("B-research FAILED:", String(e).slice(0, 200)); await shot(page, "FAIL-B-research"); }

// close any leftover overlay, then evidence linker
try {
  for (let i = 0; i < 3; i++) {
    const ov = page.locator(".modal-overlay, .modal-backdrop").first();
    if (!(await ov.isVisible().catch(() => false))) break;
    const c = ov.getByRole("button", { name: /cancel|close/i }).first();
    if (await c.count()) await c.click().catch(() => {}); else await page.keyboard.press("Escape");
    await page.waitForTimeout(500);
  }
  await page.getByLabel("Opportunities", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  await page.locator("select[aria-label='Project']").selectOption({ label: PROJ });
  await page.waitForTimeout(1200);
  await shot(page, "H11b-opp-board");
  await page.locator("div.cursor-pointer", { hasText: "guest-checkout" }).first().click();
  await page.waitForTimeout(1500);
  await shot(page, "H12b-opp-drawer");
  const linkBtn = page.getByRole("button", { name: /Link Evidence|Attach Evidence from Vault/i }).first();
  await linkBtn.click();
  await page.waitForSelector(".modal-backdrop select, .modal-card select", { timeout: 10000 });
  await shot(page, "H13b-evidence-open");
  const sel2 = page.locator(".modal-backdrop select, .modal-card select").first();
  const opts = await sel2.locator("option").all();
  log("H evidence options:", opts.length);
  if (opts.length > 1) await sel2.selectOption({ index: 1 });
  await shot(page, "H13c-evidence-filled");
  await page.getByRole("button", { name: "Attach Evidence", exact: true }).click();
  await page.waitForTimeout(2500);
  await shot(page, "H14b-evidence-done");
  const body = await page.locator("body").innerText();
  log("H evidence linked count>0:", /Supporting Evidence \([1-9]/.test(body));
} catch (e) { log("H-evidence FAILED:", String(e).slice(0, 200)); await shot(page, "FAIL-H-evidence"); }

console.log("[demo] browser errors:", errors.length ? errors.slice(0, 10) : "none");
await ctx.tracing.stop({ path: join(OUT, "trace-demo1b.zip") });
await ctx.close();
await browser.close();
