// UGA live demonstration — D outcome/evaluation + E reject/blocked-execute.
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

// ── D: outcome + evaluation ──
await stage("D-outcome", async () => {
  await page.getByLabel("Experiments", { exact: true }).first().click();
  await page.waitForTimeout(1200);
  const sel = page.locator("select[aria-label='Project'], select").first();
  if (await sel.count()) await sel.selectOption({ label: PROJ });
  await page.waitForTimeout(1200);
  // ensure row expanded: click until outcome form appears (max 2 toggles)
  for (let i = 0; i < 2; i++) {
    if (await page.locator("input[placeholder='Metric *']").first().isVisible().catch(() => false)) break;
    await page.getByText("Demo guest-checkout experiment").first().click();
    await page.waitForTimeout(1200);
  }
  await shot(page, "D13-detail-open");
  const metric = page.locator("input[placeholder='Metric *']").first();
  if (await metric.isVisible().catch(() => false)) {
    await metric.fill("checkout_completion");
    await page.locator("input[placeholder='Value *']").first().fill("0.22");
    await page.locator("input[placeholder='Sample size']").first().fill("120");
    await page.getByRole("button", { name: /Record outcome/i }).first().click();
    await page.waitForTimeout(2500);
    await shot(page, "D14-outcome");
    log("D outcome recorded via UI");
  } else log("D outcome form still not visible");
  const evalBtn = page.getByRole("button", { name: /Run evaluation/i }).first();
  if (await evalBtn.count() && await evalBtn.isVisible().catch(() => false)) {
    await evalBtn.click();
    await page.waitForTimeout(3000);
    await shot(page, "D15-eval");
    log("D evaluation run via UI");
  } else log("D eval button not visible");
});

// ── E: reject flow + blocked execute ──
await stage("E-reject", async () => {
  await page.getByLabel("Integrations", { exact: true }).first().click();
  await page.waitForTimeout(1500);
  const sel = page.locator("select[aria-label='Project'], select").first();
  if (await sel.count()) await sel.selectOption({ label: PROJ });
  await page.waitForTimeout(1200);
  await shot(page, "E10-console");
  // submit a new action to reject
  await page.getByRole("button", { name: "New action", exact: true }).first().click();
  await page.waitForTimeout(600);
  await page.locator("input.font-mono").first().fill("{\"probe\":\"reject-me\"}");
  await page.getByRole("button", { name: "Submit for approval" }).first().click();
  await page.waitForTimeout(2500);
  await shot(page, "E11-new-pending");
  // reject the newest pending action (last Reject button)
  const rejectBtns = page.getByRole("button", { name: /^Reject$/i });
  const n = await rejectBtns.count();
  log("E reject buttons:", n);
  if (n > 0) {
    await rejectBtns.last().click();
    prompts.push("demo rejection — insufficient justification");
    await page.waitForTimeout(2500);
  }
  await shot(page, "E12-rejected");
  const body = await page.locator("body").innerText();
  log("E rejected visible:", /rejected/i.test(body));
  // verify rejected action has NO execute button — check rows
  const execBtns = await page.getByRole("button", { name: /^Execute$/i }).count();
  log("E execute buttons visible:", execBtns);
});

console.log("[demo] browser errors:", errors.length ? errors.slice(0, 12) : "none");
await ctx.tracing.stop({ path: join(OUT, "trace-demo4.zip") });
await ctx.close();
await browser.close();
