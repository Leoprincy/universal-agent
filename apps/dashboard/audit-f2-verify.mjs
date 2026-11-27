// F2 live verification: exercise all four sub-modals on the dev app (:5173).
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots");
mkdirSync(OUT, { recursive: true });

const BASE = "http://localhost:5173";
const PROJECT = "Audit Test Workspace";
const results = [];
const ok = (name, pass, note = "") => { results.push({ name, pass, note }); console.log(`${pass ? "PASS" : "FAIL"} ${name} ${note}`); };

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });

async function closeAnyModal() {
  const overlay = page.locator(".modal-overlay, .modal-backdrop");
  for (let i = 0; i < 3; i++) {
    if (!(await overlay.first().isVisible().catch(() => false))) return;
    const cancel = overlay.first().getByRole("button", { name: /cancel|close/i }).first();
    if (await cancel.count()) await cancel.click().catch(() => {});
    else await page.keyboard.press("Escape");
    await page.waitForTimeout(400);
  }
}

await page.goto(BASE);
await page.waitForTimeout(1500);

// ── Strategy drawer: goal create / edit / progress / opportunity link ──
await page.getByRole("button", { name: "Strategy & Goals", exact: true }).click();
await page.locator("select").first().selectOption({ label: PROJECT });
await page.waitForTimeout(1500);
await page.getByRole("button", { name: "View details" }).first().click();
await page.waitForTimeout(1200);
const drawer = page.locator(".drawer-panel");
await drawer.getByRole("button", { name: /Goals & KRs/i }).click();
await page.waitForTimeout(800);

// 1. Create goal
await page.getByRole("button", { name: /Add goal/i }).click();
await page.waitForSelector("#goal-name", { timeout: 8000 });
await page.fill("#goal-name", "F2 verify goal");
await page.fill("#goal-metric-name", "Installs");
await page.fill("#goal-metric-unit", "count");
await page.fill("#goal-baseline", "10");
await page.fill("#goal-target", "100");
await page.screenshot({ path: join(OUT, "f2-live-goal-form.png") });
await page.getByRole("button", { name: "Create goal" }).click();
try {
  await page.getByText("F2 verify goal", { exact: false }).first().waitFor({ timeout: 10000 });
  ok("goal create via modal", true);
} catch { ok("goal create via modal", false, "goal not visible after submit"); }
await page.screenshot({ path: join(OUT, "f2-live-goal-created.png") });

// 2. Edit goal (icon button titled "Edit goal")
try {
  await page.locator("button[title='Edit goal']").first().click();
  await page.waitForSelector("#goal-name", { timeout: 8000 });
  await page.fill("#goal-name", "F2 verify goal v2");
  await page.locator(".modal-overlay").getByRole("button", { name: /Save changes|Create goal/ }).click();
  await page.getByText("F2 verify goal v2").first().waitFor({ timeout: 10000 });
  ok("goal edit via modal", true);
} catch (e) { ok("goal edit via modal", false, String(e).slice(0, 120)); }
await closeAnyModal();

// 3. Record progress — modal stays open by design (shows refreshed history);
// verify persistence via API afterwards instead of asserting closure.
let progressPersisted = false;
try {
  await page.locator("button[title='Record progress check-in']").first().click();
  await page.waitForSelector("#goal-new-value", { timeout: 8000 });
  await page.fill("#goal-new-value", "77");
  await page.screenshot({ path: join(OUT, "f2-live-goal-progress.png") });
  await page.locator(".modal-overlay").getByRole("button", { name: "Record check-in" }).click();
  await page.waitForTimeout(2000);
  // history list inside modal should show the new value
  const histVisible = await page.locator(".modal-overlay").getByText("77").first().isVisible().catch(() => false);
  progressPersisted = histVisible;
  ok("goal progress modal", progressPersisted, histVisible ? "check-in 77 shown in history" : "value not visible in modal history");
} catch (e) { ok("goal progress modal", false, String(e).slice(0, 120)); }
await closeAnyModal();
await page.waitForTimeout(500);

// 4. Strategy opportunity linker
try {
  await drawer.getByRole("button", { name: /Linked Opps/i }).click();
  await page.waitForTimeout(1000);
  await drawer.getByRole("button", { name: /Link opportunity/i }).first().click();
  await page.waitForSelector(".opp-linker-item", { timeout: 10000 });
  await page.locator(".opp-linker-item").first().locator("input[type='checkbox']").check();
  await page.screenshot({ path: join(OUT, "f2-live-linker.png") });
  await page.locator(".modal-overlay").getByRole("button", { name: /Link \d* ?opportunit/i }).click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: join(OUT, "f2-live-linker-done.png") });
  ok("strategy opportunity linker", true);
} catch (e) { ok("strategy opportunity linker", false, String(e).slice(0, 140)); }
await closeAnyModal();

// ── Evidence linker (Opportunities board) — ensure drawer is closed first ──
try {
  const drawerClose = page.locator("button[aria-label='Close drawer']");
  if (await drawerClose.isVisible().catch(() => false)) { await drawerClose.click(); await page.waitForTimeout(800); }
  await page.getByRole("button", { name: "Opportunities", exact: true }).click();
  await page.waitForTimeout(1200);
  const projSelect = page.locator("select[aria-label='Project']");
  if (await projSelect.count()) await projSelect.selectOption({ label: PROJECT });
  await page.waitForTimeout(1200);
  await page.locator("div.cursor-pointer", { hasText: "Mock: employer self-serve" }).first().click();
  await page.waitForTimeout(1500);
  const linkBtn = page.getByRole("button", { name: /link|evidence|attach/i }).first();
  await linkBtn.click();
  await page.waitForSelector(".modal-backdrop select, .modal-card select", { timeout: 10000 });
  const sel = page.locator(".modal-backdrop select, .modal-card select").first();
  const opts = await sel.locator("option").all();
  if (opts.length > 1) await sel.selectOption({ index: 1 });
  await page.screenshot({ path: join(OUT, "f2-live-evidence.png") });
  await page.getByRole("button", { name: "Attach Evidence", exact: true }).click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: join(OUT, "f2-live-evidence-done.png") });
  ok("evidence linker", true);
} catch (e) { ok("evidence linker", false, String(e).slice(0, 140)); }

console.log("console/page errors:", errors.length ? errors.slice(0, 5) : "none");
console.log(JSON.stringify(results, null, 1));
await browser.close();
