// Workflows E+F: Intelligence run via UI (mock provider) + Jobs monitoring.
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

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on("pageerror", (e) => errors.push("PAGEERROR: " + e));
page.on("console", (m) => { if (m.type() === "error") errors.push("CONSOLE: " + m.text()); });
page.on("response", (r) => { if (r.status() >= 400) errors.push(`HTTP ${r.status()} ${r.url()}`); });

await page.goto(BASE, { waitUntil: "networkidle" });

// ── F: Intelligence run via UI ───────────────────────────────────────────
await page.getByLabel("Intelligence", { exact: true }).click();
await page.waitForTimeout(1500);
const projSel = page.locator('select[aria-label="Project"]').first();
if (await projSel.count()) { await projSel.selectOption(PID); await page.waitForTimeout(1200); }
await page.screenshot({ path: join(OUT, "wf-f1-intelligence.png"), fullPage: true });

const objBox = page.getByPlaceholder(/Objective, e\.g\./);
await objBox.fill("Audit run: grow weekly active users for the test workspace");
await page.screenshot({ path: join(OUT, "wf-f2-run-form.png") });
await page.getByRole("button", { name: /^Run$/ }).click();
await page.waitForTimeout(3000);
await page.screenshot({ path: join(OUT, "wf-f3-run-submitted.png"), fullPage: true });

// poll run status via API until terminal (mock provider is fast)
let run = null;
for (let i = 0; i < 60; i++) {
  const runs = await (await fetch(`${API}/projects/${PID}/intelligence`)).json();
  const list = runs.items || runs || [];
  run = Array.isArray(list) ? list.find((r) => r.objective.includes("Audit run")) : null;
  if (run && ["succeeded", "failed", "cancelled", "timed_out"].includes(run.status)) break;
  await page.waitForTimeout(2000);
  if (i % 10 === 9) await page.screenshot({ path: join(OUT, `wf-f-poll-${i}.png`), fullPage: true });
}
say(`F run: ${run ? run.id + " status=" + run.status + " provider=" + run.provider + "/" + run.model + " calls=" + run.model_calls_used : "not found"}`);
await page.screenshot({ path: join(OUT, "wf-f4-run-final.png"), fullPage: true });

if (run) {
  const detail = await (await fetch(`${API}/projects/${PID}/intelligence/${run.id}`)).json();
  say(`F detail keys: steps=${(detail.steps || []).length} summary=${(detail.result_summary || "").slice(0, 200)}`);
  const usage = await (await fetch(`${API}/projects/${PID}/intelligence/usage`)).json();
  say(`F usage: total_calls=${usage.total_calls} tokens=${usage.total_tokens} simulated=${usage.simulated_calls}`);
  const know = await (await fetch(`${API}/projects/${PID}/intelligence/knowledge`)).json();
  say(`F knowledge items: ${(know.items || []).length}`);
}

// ── E: Jobs console — inspect the run's job + historical failures ────────
await page.getByLabel("Jobs", { exact: true }).click();
await page.waitForTimeout(1500);
const jsel = page.locator('select[aria-label="Project"]').first();
if (await jsel.count()) { await jsel.selectOption(PID).catch(() => {}); await page.waitForTimeout(1200); }
await page.screenshot({ path: join(OUT, "wf-e1-jobs.png"), fullPage: true });
const jobs = await (await fetch(`${API}/projects/${PID}/jobs`)).json();
const jlist = jobs.items || jobs || [];
say(`E jobs for audit project: ${Array.isArray(jlist) ? jlist.length : JSON.stringify(jobs).slice(0, 200)}`);
if (Array.isArray(jlist)) jlist.slice(0, 5).forEach((j) => say(`  job ${j.id.slice(0, 8)} type=${j.job_type || j.type} status=${j.status}`));

// also check ops overview for worker/scheduler health
const ops = await (await fetch(`${API}/ops/overview`)).json();
say(`E ops: workers=${ops.active_workers} scheduler=${JSON.stringify(ops.scheduler)} queue=${ops.queue_depth} failed=${ops.jobs?.failed}`);

say(`JS errors: ${errors.length}`);
errors.slice(0, 8).forEach((e) => say("  " + e.slice(0, 180)));
writeFileSync(join(OUT, "wf-ef-log.json"), JSON.stringify({ run, errors }, null, 2));
await browser.close();
