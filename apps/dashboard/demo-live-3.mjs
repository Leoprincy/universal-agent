// UGA live demonstration — D-complete (experiment lifecycle/outcome/eval) + E (integrations UI).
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
page.on("response", (r) => { if (r.status() >= 400) errors.push(`HTTP${r.status()} ${r.url().slice(-70)}`); });
const prompts = [];
page.on("dialog", async (d) => {
  const v = prompts.length ? prompts.shift() : "demo";
  log("dialog:", d.message().slice(0, 60), "→", v);
  await d.accept(v);
});
const closeAnyOverlay = async () => {
  for (let i = 0; i < 3; i++) {
    const ov = page.locator(".modal-overlay, .modal-backdrop").first();
    if (!(await ov.isVisible().catch(() => false))) return;
    const cancel = ov.getByRole("button", { name: /cancel|close/i }).first();
    if (await cancel.count()) await cancel.click().catch(() => {});
    else await page.keyboard.press("Escape");
    await page.waitForTimeout(500);
  }
};
const stage = async (name, fn) => {
  try { await fn(); log(`STAGE ${name}: done`); }
  catch (e) { log(`STAGE ${name}: FAILED — ${String(e).slice(0, 200)}`); await shot(page, `FAIL-${name}`); }
  await closeAnyOverlay();
};

await page.goto(BASE, { waitUntil: "networkidle" });

// ── D-complete: expand experiment, lifecycle, outcome, evaluation ──
await stage("D-lifecycle", async () => {
  await page.getByLabel("Experiments", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  const sel = page.locator("select[aria-label='Project'], select").first();
  if (await sel.count()) await sel.selectOption({ label: PROJ });
  await page.waitForTimeout(1200);
  // expand the experiment row (accordion)
  await page.getByText("Demo guest-checkout experiment").first().click();
  await page.waitForTimeout(1200);
  await shot(page, "D9-expanded");
  for (const label of ["Submit for review", "Start running", "Mark completed"]) {
    const btn = page.getByRole("button", { name: new RegExp(label, "i") }).first();
    if (await btn.count()) {
      await btn.click();
      // reason may be required for some transitions
      await page.waitForTimeout(1000);
      const reasonInput = page.locator("input[placeholder*='Reason']").first();
      if (await reasonInput.count() && await reasonInput.isVisible()) {
        await reasonInput.fill("demo transition");
        await page.getByRole("button", { name: /confirm|transition|submit/i }).last().click();
        await page.waitForTimeout(1200);
      }
      await page.waitForTimeout(1200);
      await shot(page, `D10-${label.replace(/\s/g, "-")}`);
      log(`D transition '${label}' clicked`);
    } else log(`D transition '${label}' not found`);
  }
  const body = await page.locator("body").innerText();
  log("D experiment status completed:", /completed/i.test(body));
});

await stage("D-outcome-eval", async () => {
  await page.getByText("Demo guest-checkout experiment").first().click().catch(() => {});
  await page.waitForTimeout(1000);
  const metric = page.locator("input[placeholder='Metric *']").first();
  if (await metric.count()) {
    await metric.fill("checkout_completion");
    await page.locator("input[placeholder='Value *']").first().fill("0.22");
    await page.locator("input[placeholder='Sample size']").first().fill("120");
    await page.getByRole("button", { name: /Record outcome/i }).first().click();
    await page.waitForTimeout(2000);
    await shot(page, "D11-outcome");
    log("D outcome recorded via UI");
  } else log("D outcome form not visible");
  const evalBtn = page.getByRole("button", { name: /Run evaluation/i }).first();
  if (await evalBtn.count()) { await evalBtn.click(); await page.waitForTimeout(2500); await shot(page, "D12-eval"); log("D evaluation run via UI"); }
  else log("D eval button not found");
});

// ── E. Integrations — full UI lifecycle ─────────────────────
await stage("E-provider", async () => {
  await page.getByLabel("Integrations", { exact: true }).first().click();
  await page.waitForTimeout(1500);
  const sel = page.locator("select[aria-label='Project'], select").first();
  if (await sel.count()) await sel.selectOption({ label: PROJ });
  await page.waitForTimeout(1200);
  await shot(page, "E1-console");
  await page.getByRole("button", { name: /^Provider$/i }).first().click();
  await page.waitForTimeout(600);
  await page.locator("input[placeholder*='Sandbox Channel']").fill("Demo Sandbox Provider");
  await shot(page, "E2-provider-form");
  await page.getByRole("button", { name: "Create", exact: true }).first().click();
  await page.waitForTimeout(2500);
  await shot(page, "E3-provider-created");
  const body = await page.locator("body").innerText();
  log("E provider visible:", body.includes("Demo Sandbox Provider"));
});

await stage("E-credential-actions", async () => {
  // set credential (window.prompt auto-answered)
  prompts.push("{\"demo\":\"secret\"}");
  const credBtn = page.getByRole("button", { name: /Set credential/i }).first();
  if (await credBtn.count()) { await credBtn.click(); await page.waitForTimeout(2500); }
  await shot(page, "E4-credential");
  // open action form + submit two actions
  const actionToggle = page.locator("button", { hasText: /action/i }).first();
  if (await actionToggle.count()) { await actionToggle.click(); await page.waitForTimeout(600); }
  await shot(page, "E5-action-form");
  for (let i = 0; i < 2; i++) {
    const submit = page.getByRole("button", { name: "Submit for approval" }).first();
    if (await submit.count()) { await submit.click(); await page.waitForTimeout(2000); }
  }
  await shot(page, "E6-actions-pending");
  const body = await page.locator("body").innerText();
  log("E pending actions:", (body.match(/pending_approval|Pending/g) || []).length);
});

await stage("E-decisions-execute", async () => {
  // approve first pending, reject second
  const approveBtn = page.getByRole("button", { name: /^Approve$/i }).first();
  if (await approveBtn.count()) { await approveBtn.click(); await page.waitForTimeout(2500); }
  await shot(page, "E7-approved");
  const rejectBtn = page.getByRole("button", { name: /^Reject$/i }).first();
  if (await rejectBtn.count()) { await rejectBtn.click(); prompts.push("demo rejection — not needed"); await page.waitForTimeout(2500); }
  await shot(page, "E8-rejected");
  const execBtn = page.getByRole("button", { name: /^Execute$/i }).first();
  if (await execBtn.count()) { await execBtn.click(); await page.waitForTimeout(3000); }
  await shot(page, "E9-executed");
  const body = await page.locator("body").innerText();
  log("E final statuses — approved:", /approved/i.test(body), "rejected:", /rejected/i.test(body), "succeeded:", /succeeded/i.test(body));
});

console.log("[demo] browser errors:", errors.length ? errors.slice(0, 12) : "none");
await ctx.tracing.stop({ path: join(OUT, "trace-demo3.zip") });
await ctx.close();
await browser.close();
