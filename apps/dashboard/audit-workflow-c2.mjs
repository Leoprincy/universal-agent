// Workflow C2: drive experiment lifecycle + outcome + evaluation via UI.
import { chromium } from "playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots");
const BASE = "http://localhost:5173";
const API = "http://127.0.0.1:8000/api/v1";
const say = (m) => console.log(m);

const projects = await (await fetch(`${API}/projects`)).json();
const audit = projects.items.find((p) => p.name === "Audit Test Workspace");
const PID = audit.id;
const strategies = await (await fetch(`${API}/projects/${PID}/strategies`)).json();
const strat = (Array.isArray(strategies) ? strategies : strategies.items).find((s) => s.name === "Audit Growth Strategy");
const SID = strat.id;

const exps = await (await fetch(`${API}/projects/${PID}/strategies/${SID}/experiments`)).json();
const exp = (exps.items || []).find((e) => e.name === "Audit onboarding experiment");
say(`experiment ${exp.id} status=${exp.status}`);

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on("pageerror", (e) => errors.push("PAGEERROR: " + e));
page.on("console", (m) => { if (m.type() === "error") errors.push("CONSOLE: " + m.text()); });
page.on("response", (r) => { if (r.status() >= 400) errors.push(`HTTP ${r.status()} ${r.url()}`); });

await page.goto(BASE, { waitUntil: "networkidle" });
await page.getByLabel("Experiments", { exact: true }).click();
await page.waitForTimeout(1500);
await page.locator('select[aria-label="Project"]').first().selectOption(PID);
await page.waitForTimeout(800);
await page.locator('select[aria-label="Strategy"], select').nth(1).selectOption(SID).catch(() => {});
await page.waitForTimeout(1200);

// expand the experiment row
await page.getByText("Audit onboarding experiment").first().click();
await page.waitForTimeout(1200);
await page.screenshot({ path: join(OUT, "wf-c6-expanded.png"), fullPage: true });

// transition draft -> in_review
const submitReview = page.getByRole("button", { name: /Submit for review/i });
if (await submitReview.count()) {
  await submitReview.first().click();
  await page.waitForTimeout(1500);
  say("transitioned to in_review");
} else say("no 'Submit for review' button (status may already be past draft)");
await page.screenshot({ path: join(OUT, "wf-c7-inreview.png"), fullPage: true });

// record outcome (form visible for in_review/running/completed)
const metricInput = page.getByPlaceholder("Metric *").first();
if (await metricInput.count()) {
  await metricInput.fill("signup_completion_rate");
  await page.getByPlaceholder("Value *").first().fill("0.62");
  await page.getByPlaceholder("Sample size").first().fill("200");
  await page.getByPlaceholder("Notes").first().fill("Audit outcome: 124/200 completed signup");
  await page.getByRole("button", { name: "Record outcome" }).click();
  await page.waitForTimeout(2000);
  say("outcome recorded via UI");
} else say("outcome form NOT visible — status gate?");
await page.screenshot({ path: join(OUT, "wf-c8-outcome.png"), fullPage: true });

// evaluate
const evalBtn = page.getByRole("button", { name: /Run evaluation/i });
if (await evalBtn.count()) {
  await evalBtn.first().click();
  await page.waitForTimeout(2500);
  say("evaluation triggered via UI");
} else say("no 'Run evaluation' button");
await page.screenshot({ path: join(OUT, "wf-c9-evaluated.png"), fullPage: true });

const detail = await (await fetch(`${API}/projects/${PID}/strategies/${SID}/experiments/${exp.id}`)).json();
say(`final status=${detail.status}`);
say(`outcomes=${(detail.outcomes || []).length} evaluations=${(detail.evaluations || []).length}`);
const learn = await (await fetch(`${API}/projects/${PID}/learnings`)).json().catch(() => null);
say(`learnings: ${JSON.stringify(learn).slice(0, 300)}`);

say(`JS errors: ${errors.length}`);
errors.slice(0, 8).forEach((e) => say("  " + e.slice(0, 180)));
writeFileSync(join(OUT, "wf-c2-log.json"), JSON.stringify({ detail, errors }, null, 2));
await browser.close();
