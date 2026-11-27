// UGA live demonstration — stages D (experiments+learnings), E (integrations), F+G (jobs+intelligence).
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
// auto-answer window.prompt dialogs with queued values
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
const pickProject = async (sel) => {
  const s = page.locator(sel).first();
  if (await s.count()) await s.selectOption({ label: PROJ });
  await page.waitForTimeout(1200);
};

await page.goto(BASE, { waitUntil: "networkidle" });

// ── D. Experiments ───────────────────────────────────────────
await stage("D-experiment", async () => {
  await page.getByLabel("Experiments", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  await pickProject("select[aria-label='Project'], select");
  await shot(page, "D1-console");
  await page.getByRole("button", { name: /New experiment/i }).click();
  await page.waitForTimeout(600);
  await page.locator("input[placeholder='Name *']").fill("Demo guest-checkout experiment");
  await page.locator("input[placeholder='Hypothesis']").fill("Guest checkout lifts completion 15%");
  await page.locator("input[placeholder='Success metric name']").fill("checkout_completion");
  await page.locator("input[placeholder='Threshold']").fill("0.15");
  await page.locator("input[placeholder='Min sample size (optional)']").fill("50");
  await shot(page, "D2-form");
  await page.getByRole("button", { name: "Create", exact: true }).last().click();
  await page.waitForTimeout(2000);
  await shot(page, "D3-created");
  // lifecycle: draft → in_review → running → completed
  for (const label of ["Submit for review", "Start running", "Mark completed"]) {
    const btn = page.getByRole("button", { name: new RegExp(label, "i") }).first();
    if (await btn.count()) { await btn.click(); await page.waitForTimeout(1200); await shot(page, `D4-${label.replace(/\s/g, "-")}`); }
    else log(`D transition '${label}' button not found`);
  }
  const body = await page.locator("body").innerText();
  log("D experiment completed:", /completed/i.test(body));
});

await stage("D-outcome-eval", async () => {
  // expand experiment row if collapsed, record outcome
  await page.getByText("Demo guest-checkout experiment").first().click().catch(() => {});
  await page.waitForTimeout(1200);
  await shot(page, "D5-detail");
  const metric = page.locator("input[placeholder='Metric *']").first();
  if (await metric.count()) {
    await metric.fill("checkout_completion");
    await page.locator("input[placeholder='Value *']").first().fill("0.22");
    await page.locator("input[placeholder='Sample size']").first().fill("120");
    await page.getByRole("button", { name: /Record outcome/i }).first().click();
    await page.waitForTimeout(2000);
    await shot(page, "D6-outcome");
    log("D outcome recorded");
  } else log("D outcome form not visible");
  const evalBtn = page.getByRole("button", { name: /Run evaluation/i }).first();
  if (await evalBtn.count()) { await evalBtn.click(); await page.waitForTimeout(2500); await shot(page, "D7-eval"); log("D evaluation run"); }
});

await stage("D-learnings", async () => {
  await page.getByLabel("Learnings", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  await pickProject("select[aria-label='Project']");
  await page.getByRole("button", { name: /New learning/i }).click();
  await page.waitForTimeout(600);
  await page.locator("input[placeholder='Title *']").fill("Demo learning: checkout friction confirmed");
  await page.locator("textarea[placeholder='Insight *']").fill("Guest checkout prototype shows completion lift in demo cohort.");
  await page.getByRole("button", { name: "Create candidate" }).click();
  await page.waitForTimeout(2000);
  await shot(page, "D8-learning");
  const body = await page.locator("body").innerText();
  log("D learning visible:", body.includes("checkout friction confirmed"));
});

// ── E. Integrations (full UI, sandbox only) ────────────────
await stage("E-integrations", async () => {
  await page.getByLabel("Integrations", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  await pickProject("select[aria-label='Project'], select");
  await shot(page, "E1-console");
  // create sandbox provider via UI
  const provBtn = page.getByRole("button", { name: /provider|sandbox|new/i }).first();
  await shot(page, "E2-before-provider");
  // provider form toggle
  const toggle = page.locator("button", { hasText: /provider/i }).first();
  if (await toggle.count()) await toggle.click();
  await page.waitForTimeout(600);
  const nameInput = page.locator("input[placeholder*='provider' i], input[placeholder*='name' i]").first();
  if (await nameInput.count()) {
    await nameInput.fill(`demo-sandbox-${Date.now()}`);
    await page.getByRole("button", { name: /create provider|save|add provider/i }).first().click();
    await page.waitForTimeout(2000);
  }
  await shot(page, "E3-provider");
  // set credential via prompt dialog
  prompts.push("{\"demo\":\"credential\"}");
  const credBtn = page.getByRole("button", { name: /Set credential|Rotate credential/i }).first();
  if (await credBtn.count()) { await credBtn.click(); await page.waitForTimeout(2000); }
  await shot(page, "E4-credential");
  // submit action for approval
  const actBtn = page.getByRole("button", { name: /Submit for approval/i }).first();
  if (await actBtn.count()) { await actBtn.click(); await page.waitForTimeout(2000); }
  await shot(page, "E5-action-pending");
  // approve one, reject another
  const approveBtns = page.getByRole("button", { name: /Approve/i });
  const rejectBtns = page.getByRole("button", { name: /Reject/i });
  if (await approveBtns.count()) { await approveBtns.first().click(); prompts.push(""); await page.waitForTimeout(2000); }
  await shot(page, "E6-approved");
  if (await rejectBtns.count()) { await rejectBtns.first().click(); prompts.push("demo rejection reason"); await page.waitForTimeout(2000); }
  await shot(page, "E7-rejected");
  // execute approved
  const execBtn = page.getByRole("button", { name: /^Execute$/i }).first();
  if (await execBtn.count()) { await execBtn.click(); await page.waitForTimeout(2500); await shot(page, "E8-executed"); }
  const body = await page.locator("body").innerText();
  log("E statuses present:", /approved/i.test(body), /rejected/i.test(body), /succeeded/i.test(body));
});

// ── F+G. Intelligence run via UI → job → result ─────────────
await stage("G-intelligence", async () => {
  await page.getByLabel("Intelligence", { exact: true }).first().click();
  await page.waitForTimeout(1500);
  await pickProject("select[aria-label='Project'], select");
  await shot(page, "G1-console");
  await page.locator("textarea[placeholder*='Objective']").fill("Demo: identify low-cost growth experiments for student checkout app");
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await page.waitForTimeout(3000);
  await shot(page, "G2-run-submitted");
  // wait for completion (mock provider, ~30-60s)
  let done = false;
  for (let i = 0; i < 24; i++) {
    await page.waitForTimeout(5000);
    const body = await page.locator("body").innerText();
    if (/succeeded|failed|completed/i.test(body) && /Demo: identify/.test(body)) { done = true; break; }
  }
  await shot(page, "G3-run-state");
  log("G run finished observed:", done);
  // open run detail
  await page.getByText("Demo: identify low-cost").first().click().catch(() => {});
  await page.waitForTimeout(2000);
  await shot(page, "G4-run-detail");
  const body = await page.locator("body").innerText();
  log("G mock label visible:", /mock/i.test(body), "| steps/findings present:", /step|finding|opportunit/i.test(body));
});

// ── F. Jobs console ──────────────────────────────────────────
await stage("F-jobs", async () => {
  await page.getByLabel("Jobs", { exact: true }).first().click();
  await page.waitForTimeout(2000);
  await shot(page, "F1-jobs");
  const body = await page.locator("body").innerText();
  log("F intelligence.run job visible:", /intelligence\.run/i.test(body), "| worker alive:", /worker-/i.test(body));
});

console.log("[demo] browser errors:", errors.length ? errors.slice(0, 12) : "none");
await ctx.tracing.stop({ path: join(OUT, "trace-demo2.zip") });
await ctx.close();
await browser.close();
