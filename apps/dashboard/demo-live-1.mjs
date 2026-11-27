// UGA live demonstration — stages A,B,C,H on a fresh isolated project.
// Real browser via Playwright: video + trace + screenshots per step.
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
page.on("requestfailed", (r) => errors.push(`REQFAIL ${r.url()}`));
page.on("response", (r) => { if (r.status() >= 400) errors.push(`HTTP${r.status()} ${r.url()}`); });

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
await shot(page, "00-loaded");

// ── A. Projects ──────────────────────────────────────────────
await stage("A-create-project", async () => {
  await page.getByLabel("Projects", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  await shot(page, "A1-projects");
  const bodyBefore = await page.locator("body").innerText();
  if (bodyBefore.includes(PROJ)) { log("A project already exists — skipping create"); await shot(page, "A1b-exists"); }
  else {
    await page.getByRole("button", { name: /New project/i }).click();
    await page.waitForTimeout(600);
    await shot(page, "A2-modal");
    await page.fill("#proj-name", PROJ);
    await page.fill("#proj-desc", "Isolated workspace created during supervised live demonstration.");
    await page.fill("#proj-audience", "UGA release auditors");
    await page.getByRole("button", { name: "Create project" }).click();
    await page.waitForTimeout(2000);
    await shot(page, "A3-created");
  }
  // refresh and prove persistence
  await page.reload({ waitUntil: "networkidle" });
  await page.getByLabel("Projects", { exact: true }).first().click();
  await page.waitForTimeout(1500);
  await shot(page, "A4-after-refresh");
  const body = await page.locator("body").innerText();
  log("A persist after refresh:", body.includes(PROJ));
});

// ── B. Research + Opportunity ────────────────────────────────
await stage("B-research", async () => {
  await page.getByLabel("Research Vault", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  const sel = page.locator("select[aria-label='Project']");
  if (await sel.count()) await sel.selectOption({ label: PROJ });
  await page.waitForTimeout(1000);
  await shot(page, "B1-vault");
  await page.getByRole("button", { name: /Add Evidence|Add First Evidence/i }).first().click();
  await page.waitForTimeout(800);
  await shot(page, "B2-form");
  await page.locator("input[placeholder*='Student survey']").fill("Demo: users abandon onboarding at payment step");
  await page.locator("select[aria-label='Source type']").selectOption("user_interview");
  // required: Source Name / Platform + Verbatim Evidence Quote
  await page.locator("input[placeholder*='Participant']").fill("Demo interview batch");
  await page.locator("textarea[placeholder*='Exact words']").fill("\"I closed the app when it asked for card details.\"");
  await page.locator("textarea[placeholder*='Factual statement']").fill("Observed 4 of 10 demo interviews cited payment friction.");
  await shot(page, "B2b-form-filled");
  await page.getByRole("button", { name: "Save Record" }).click();
  await page.waitForTimeout(2500);
  const modalGone = !(await page.locator(".modal-backdrop, .modal-overlay").first().isVisible().catch(() => false));
  log("B research modal closed:", modalGone);
  await shot(page, "B3-saved");
  const body = await page.locator("body").innerText();
  log("B research persisted:", body.includes("payment step"));
});

await stage("B-opportunity", async () => {
  await page.getByLabel("Opportunities", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  const sel = page.locator("select[aria-label='Project']");
  if (await sel.count()) await sel.selectOption({ label: PROJ });
  await page.waitForTimeout(1000);
  await shot(page, "B4-board");
  await page.getByRole("button", { name: /New Opportunity/i }).click();
  await page.waitForTimeout(600);
  await shot(page, "B5-opp-form");
  const modal = page.locator(".modal-backdrop, .modal-overlay").last();
  await modal.locator("input[placeholder*='One-Tap']").fill("Demo: guest-checkout for student shoppers");
  await modal.locator("select[aria-label='Category']").selectOption("acquisition");
  await modal.locator("input[placeholder*='retail shifts'], input[placeholder*='students seeking']").first().fill("Student shoppers");
  await modal.locator("textarea[placeholder*='friction']").fill("Students abandon checkout when asked to create an account.");
  await modal.locator("textarea[placeholder*='If we']").fill("If we add guest checkout, then checkout completion will rise 15% because account creation is the top drop-off.");
  await modal.locator("textarea[placeholder*='vehicle']").fill("Single-page guest checkout prototype.");
  await page.getByRole("button", { name: "Create Draft Opportunity" }).click();
  await page.waitForTimeout(2500);
  await shot(page, "B6-opp-created");
  const body = await page.locator("body").innerText();
  log("B opportunity persisted:", body.includes("guest-checkout"));
});

// ── B2. Transition opportunity draft → in_review via UI (needed for linker) ──
await stage("B-opp-transition", async () => {
  await page.locator("div.cursor-pointer", { hasText: "guest-checkout" }).first().click();
  await page.waitForTimeout(1500);
  await shot(page, "B7-opp-drawer");
  await page.getByRole("button", { name: /Transition to in review/i }).click();
  await page.waitForTimeout(800);
  await shot(page, "B8-transition-modal");
  await page.getByRole("button", { name: "Confirm Transition" }).click();
  await page.waitForTimeout(2000);
  await shot(page, "B9-transitioned");
  const body = await page.locator("body").innerText();
  log("B opp status now in_review:", /in review/i.test(body));
  const close = page.locator("button[aria-label='Close drawer'], button[aria-label='Close modal']").first();
  if (await close.count()) await close.click().catch(() => {});
  await page.waitForTimeout(500);
});

// ── C+H. Strategy, goals, all four modals ────────────────────
await stage("C-strategy", async () => {
  await page.getByLabel("Strategy & Goals", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  const sel = page.locator("select").first();
  if (await sel.count()) await sel.selectOption({ label: PROJ });
  await page.waitForTimeout(1000);
  await shot(page, "C1-canvas");
  await page.getByRole("button", { name: /New strategy/i }).first().click();
  await page.waitForTimeout(600);
  await shot(page, "C2-strat-form");
  await page.fill("#cs-name", "Demo Growth Strategy");
  await page.fill("#cs-vision", "Become the default checkout for student shoppers.");
  await page.fill("#cs-audience", "University students");
  await page.locator("#cs-horizon").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Create strategy" }).click();
  await page.waitForTimeout(2000);
  await shot(page, "C3-strat-created");
  const body = await page.locator("body").innerText();
  log("C strategy persisted:", body.includes("Demo Growth Strategy"));
});

await stage("H-goal-create-edit", async () => {
  // open drawer for the demo strategy
  await page.getByRole("button", { name: "View details" }).first().click();
  await page.waitForTimeout(1200);
  const drawer = page.locator(".drawer-panel");
  await drawer.getByRole("button", { name: /Goals & KRs/i }).click();
  await page.waitForTimeout(800);
  await shot(page, "H1-goals-tab");
  // create goal
  await page.getByRole("button", { name: /Add goal/i }).click();
  await page.waitForSelector("#goal-name", { timeout: 8000 });
  await shot(page, "H2-goal-editor-open");
  await page.fill("#goal-name", "Demo: 500 demo checkouts");
  await page.fill("#goal-metric-name", "Checkouts");
  await page.fill("#goal-metric-unit", "count");
  await page.fill("#goal-baseline", "100");
  await page.fill("#goal-target", "500");
  await shot(page, "H3-goal-filled");
  await page.getByRole("button", { name: "Create goal" }).click();
  await page.getByText("Demo: 500 demo checkouts").waitFor({ timeout: 10000 });
  await shot(page, "H4-goal-created");
  log("H goal created via modal");
  // edit goal
  await page.locator("button[title='Edit goal']").first().click();
  await page.waitForSelector("#goal-name", { timeout: 8000 });
  await page.fill("#goal-name", "Demo: 500 demo checkouts v2");
  await page.locator(".modal-overlay").getByRole("button", { name: /Save changes|Create goal/ }).click();
  await page.getByText("Demo: 500 demo checkouts v2").waitFor({ timeout: 10000 });
  await shot(page, "H5-goal-edited");
  log("H goal edited via modal");
});

await stage("H-goal-progress", async () => {
  const drawer = page.locator(".drawer-panel");
  await page.locator("button[title='Record progress check-in']").first().click();
  await page.waitForSelector("#goal-new-value", { timeout: 8000 });
  await shot(page, "H6-progress-open");
  await page.fill("#goal-new-value", "250");
  await page.locator(".modal-overlay").getByRole("button", { name: "Record check-in" }).click();
  await page.waitForTimeout(2000);
  await shot(page, "H7-progress-recorded");
  const vis = await page.locator(".modal-overlay").getByText("250").first().isVisible().catch(() => false);
  log("H progress check-in visible:", vis);
  // close modal via its Cancel/close
  const cancel = page.locator(".modal-overlay").getByRole("button", { name: /cancel|close/i }).first();
  if (await cancel.count()) await cancel.click(); else await page.keyboard.press("Escape");
  await page.waitForTimeout(600);
});

await stage("H-linkers", async () => {
  const drawer = page.locator(".drawer-panel");
  // transition the opportunity to in_review via UI first (needed for draft strategy linking)
  // open opportunity card on Opportunities page is separate; do transition via API supplement below if needed.
  await drawer.getByRole("button", { name: /Linked Opps/i }).click();
  await page.waitForTimeout(1000);
  await shot(page, "H8-linked-opps");
  await drawer.getByRole("button", { name: /Link opportunity/i }).first().click();
  await page.waitForTimeout(1500);
  await shot(page, "H9-linker-open");
  const items = page.locator(".opp-linker-item");
  const n = await items.count();
  log("H linker eligible items:", n);
  if (n > 0) {
    await items.first().locator("input[type='checkbox']").check();
    await page.locator(".modal-overlay").getByRole("button", { name: /Link \d* ?opportunit/i }).click();
    await page.waitForTimeout(2000);
    await shot(page, "H10-linker-done");
    log("H opportunity linked via modal");
  } else {
    log("H linker: no eligible opportunities (needs in_review/approved)");
    await page.keyboard.press("Escape");
  }
});

await stage("H-evidence-linker", async () => {
  const drawerClose = page.locator("button[aria-label='Close drawer']");
  if (await drawerClose.isVisible().catch(() => false)) { await drawerClose.click(); await page.waitForTimeout(800); }
  await page.getByLabel("Opportunities", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  const sel = page.locator("select[aria-label='Project']");
  if (await sel.count()) await sel.selectOption({ label: PROJ });
  await page.waitForTimeout(1200);
  await shot(page, "H11-opp-board");
  await page.locator("div.cursor-pointer", { hasText: "guest-checkout" }).first().click();
  await page.waitForTimeout(1500);
  await shot(page, "H12-opp-drawer");
  // evidence linker button inside opportunity drawer
  const linkBtn = page.getByRole("button", { name: /link evidence|attach evidence|evidence/i }).first();
  await linkBtn.click();
  await page.waitForSelector(".modal-backdrop select, .modal-card select", { timeout: 10000 });
  await shot(page, "H13-evidence-open");
  const sel2 = page.locator(".modal-backdrop select, .modal-card select").first();
  const opts = await sel2.locator("option").all();
  log("H evidence options:", opts.length);
  if (opts.length > 1) await sel2.selectOption({ index: 1 });
  await page.getByRole("button", { name: "Attach Evidence", exact: true }).click();
  await page.waitForTimeout(2000);
  await shot(page, "H14-evidence-done");
  log("H evidence attach attempted");
});

console.log("[demo] browser errors:", errors.length ? errors.slice(0, 10) : "none");
await ctx.tracing.stop({ path: join(OUT, "trace-demo1.zip") });
await ctx.close();
await browser.close();
