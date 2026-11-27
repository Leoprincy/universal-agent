// Workflow B: strategy + goal via UI on the audit project.
import { chromium } from "playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots");
mkdirSync(OUT, { recursive: true });
const BASE = "http://localhost:5173";
const API = "http://127.0.0.1:8000/api/v1";
const say = (m) => console.log(m);

const projects = await (await fetch(`${API}/projects`)).json();
const audit = (projects.items || []).find((p) => p.name === "Audit Test Workspace");
if (!audit) { say("audit project missing"); process.exit(1); }

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on("pageerror", (e) => errors.push("PAGEERROR: " + e));
page.on("console", (m) => { if (m.type() === "error") errors.push("CONSOLE: " + m.text()); });
page.on("response", (r) => { if (r.status() >= 400) errors.push(`HTTP ${r.status()} ${r.url()}`); });

await page.goto(BASE, { waitUntil: "networkidle" });
await page.getByLabel("Strategy & Goals", { exact: true }).click();
await page.waitForTimeout(1500);

// select audit project
const sel = page.locator('select[aria-label="Select project"]').first();
await sel.selectOption(audit.id);
await page.waitForTimeout(1500);
await page.screenshot({ path: join(OUT, "wf-b1-strategy-page.png"), fullPage: true });

// create strategy via UI (skip if it already exists from a prior run)
let strategies = await (await fetch(`${API}/projects/${audit.id}/strategies`)).json();
const list = Array.isArray(strategies) ? strategies : (strategies.items || []);
let strat = list.find((s) => s.name === "Audit Growth Strategy");
if (!strat) {
  await page.getByRole("button", { name: /New strategy/i }).first().click();
await page.waitForSelector("#cs-name");
await page.fill("#cs-name", "Audit Growth Strategy");
await page.fill("#cs-vision", "Become the default part-time job app for students");
await page.fill("#cs-audience", "University students seeking part-time work");
await page.selectOption("#cs-horizon", "medium_term");
await page.fill("#cs-budget", "5000");
await page.fill("#cs-currency", "USD");
await page.fill("#cs-desc", "Created during live audit");
await page.screenshot({ path: join(OUT, "wf-b2-strategy-form.png") });
  await page.getByRole("button", { name: "Create strategy" }).click();
  await page.waitForTimeout(2000);
  await page.screenshot({ path: join(OUT, "wf-b3-strategy-created.png"), fullPage: true });
  strategies = await (await fetch(`${API}/projects/${audit.id}/strategies`)).json();
  strat = (Array.isArray(strategies) ? strategies : (strategies.items || [])).find((s) => s.name === "Audit Growth Strategy");
}
say(`B1 strategy: ${strat ? strat.id + " status=" + strat.status : "NOT FOUND"}`);

if (strat) {
  // open drawer via "View details" on the strategy card, then Goals tab
  const viewBtn = page.getByRole("button", { name: "View details" }).first();
  await viewBtn.click();
  await page.waitForTimeout(1500);
  await page.getByRole("button", { name: /Goals & KRs/i }).first().click();
  await page.waitForTimeout(1200);
  await page.screenshot({ path: join(OUT, "wf-b4-strategy-drawer.png"), fullPage: true });
  const addGoal = page.getByRole("button", { name: /Add goal/i }).first();
  if (await addGoal.count()) {
    await addGoal.click();
    await page.waitForTimeout(800);
    await page.fill("#goal-name", "Reach 100 weekly active users");
    await page.fill("#goal-description", "Audit goal");
    await page.fill("#goal-metric-name", "Weekly Active Users");
    await page.fill("#goal-metric-unit", "users");
    await page.fill("#goal-baseline", "10");
    await page.fill("#goal-target", "100");
    await page.screenshot({ path: join(OUT, "wf-b5-goal-form.png") });
    await page.getByRole("button", { name: "Create goal" }).click();
    await page.waitForTimeout(2000);
    await page.screenshot({ path: join(OUT, "wf-b6-goal-saved.png"), fullPage: true });
  } else say("B2 'Add goal' button not found in drawer");

  const goals = await (await fetch(`${API}/projects/${audit.id}/strategies/${strat.id}/goals`)).json().catch(() => null);
  say(`B2 goals: ${JSON.stringify(goals).slice(0, 300)}`);
}

say(`JS errors: ${errors.length}`);
errors.slice(0, 8).forEach((e) => say("  " + e.slice(0, 180)));
writeFileSync(join(OUT, "wf-b-log.json"), JSON.stringify({ strategy: strat, errors }, null, 2));
await browser.close();
