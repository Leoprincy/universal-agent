// Workflow C: experiment create + outcome via UI on audit project.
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
const audit = projects.items.find((p) => p.name === "Audit Test Workspace");
const strategies = await (await fetch(`${API}/projects/${audit.id}/strategies`)).json();
const stratList = Array.isArray(strategies) ? strategies : strategies.items || [];
const strat = stratList.find((s) => s.name === "Audit Growth Strategy");

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on("pageerror", (e) => errors.push("PAGEERROR: " + e));
page.on("console", (m) => { if (m.type() === "error") errors.push("CONSOLE: " + m.text()); });
page.on("response", (r) => { if (r.status() >= 400) errors.push(`HTTP ${r.status()} ${r.url()}`); });

await page.goto(BASE, { waitUntil: "networkidle" });
await page.getByLabel("Experiments", { exact: true }).click();
await page.waitForTimeout(1500);
await page.screenshot({ path: join(OUT, "wf-c1-experiments.png"), fullPage: true });

// select project + strategy
const projSel = page.locator('select[aria-label="Project"]').first();
if (await projSel.count()) { await projSel.selectOption(audit.id); await page.waitForTimeout(800); }
const stratSel = page.locator('select[aria-label="Strategy"], select').nth(1);
if (await stratSel.count()) {
  const opts = await stratSel.locator("option").allInnerTexts();
  say("strategy options: " + JSON.stringify(opts.slice(0, 6)));
  const hasAudit = await stratSel.locator(`option[value="${strat.id}"]`).count();
  if (hasAudit) { await stratSel.selectOption(strat.id); await page.waitForTimeout(800); }
}

// create experiment
await page.getByRole("button", { name: /New experiment/i }).click();
await page.waitForTimeout(500);
await page.getByPlaceholder("Name *").fill("Audit onboarding experiment");
await page.getByPlaceholder("Hypothesis").fill("Shortening signup to 2 fields raises completion");
await page.getByPlaceholder("Success metric name").fill("Signup completion rate");
await page.screenshot({ path: join(OUT, "wf-c2-exp-form.png") });
await page.getByRole("button", { name: "Create", exact: true }).click();
await page.waitForTimeout(2000);
await page.screenshot({ path: join(OUT, "wf-c3-exp-created.png"), fullPage: true });

const exps = await (await fetch(`${API}/projects/${audit.id}/experiments`)).json().catch(async () => {
  return await (await fetch(`${API}/projects/${audit.id}/strategies/${strat.id}/experiments`)).json();
});
const expList = Array.isArray(exps) ? exps : exps.items || [];
const exp = expList.find((e) => e.name === "Audit onboarding experiment");
say(`C1 experiment: ${exp ? exp.id + " status=" + exp.status : "NOT FOUND " + JSON.stringify(exps).slice(0, 200)}`);

if (exp) {
  // expand experiment row and record an outcome via UI
  const row = page.getByText("Audit onboarding experiment").first();
  await row.click().catch(() => {});
  await page.waitForTimeout(1200);
  await page.screenshot({ path: join(OUT, "wf-c4-exp-detail.png"), fullPage: true });
  const metricInput = page.getByPlaceholder("Metric *").first();
  if (await metricInput.count()) {
    await metricInput.fill("signup_completion_rate");
    await page.getByPlaceholder("Value *").first().fill("0.62");
    await page.getByPlaceholder("Sample size").first().fill("200");
    await page.getByPlaceholder("Notes").first().fill("Audit outcome observation");
    // find the outcome submit button near the form
    const submit = page.getByRole("button", { name: /record|add|save|submit/i }).last();
    await submit.click().catch((e) => say("outcome submit click failed: " + e.message.slice(0, 120)));
    await page.waitForTimeout(2000);
    await page.screenshot({ path: join(OUT, "wf-c5-outcome.png"), fullPage: true });
  } else say("C2 outcome form not visible");
  const detail = await (await fetch(`${API}/projects/${audit.id}/experiments/${exp.id}`)).json().catch(() => null);
  say(`C2 experiment detail: ${JSON.stringify(detail).slice(0, 400)}`);
}

say(`JS errors: ${errors.length}`);
errors.slice(0, 8).forEach((e) => say("  " + e.slice(0, 180)));
writeFileSync(join(OUT, "wf-c-log.json"), JSON.stringify({ experiment: exp, errors }, null, 2));
await browser.close();
