// Workflow A: create isolated project via UI, add research record via UI.
import { chromium } from "playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots");
mkdirSync(OUT, { recursive: true });
const BASE = "http://localhost:5173";
const API = "http://127.0.0.1:8000/api/v1";

const log = [];
const say = (m) => { console.log(m); log.push(m); };

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on("pageerror", (e) => errors.push("PAGEERROR: " + e));
page.on("console", (m) => { if (m.type() === "error") errors.push("CONSOLE: " + m.text()); });
page.on("response", (r) => { if (r.status() >= 400) errors.push(`HTTP ${r.status()} ${r.url()}`); });

await page.goto(BASE, { waitUntil: "networkidle" });

// ── A1: create project via UI ────────────────────────────────────────────
let projects = await (await fetch(`${API}/projects`)).json();
let audit = (projects.items || []).find((p) => p.name === "Audit Test Workspace");
if (!audit) {
  await page.getByLabel("Projects", { exact: true }).click();
  await page.waitForTimeout(800);
  await page.getByRole("button", { name: /New project/i }).click();
  await page.waitForSelector("#proj-name");
  await page.fill("#proj-name", "Audit Test Workspace");
  await page.selectOption("#proj-category", "other");
  await page.fill("#proj-desc", "Isolated workspace created during live runtime audit.");
  await page.fill("#proj-audience", "UGA audit");
  await page.screenshot({ path: join(OUT, "wf-a1-create-form.png") });
  await page.getByRole("button", { name: "Create project" }).click();
  await page.waitForTimeout(2000);
  await page.screenshot({ path: join(OUT, "wf-a2-project-created.png"), fullPage: true });
  projects = await (await fetch(`${API}/projects`)).json();
  audit = (projects.items || []).find((p) => p.name === "Audit Test Workspace");
}
say(`A1 project: ${audit ? audit.id + " status=" + audit.status : "NOT FOUND"}`);
if (!audit) { writeFileSync(join(OUT, "wf-a-errors.json"), JSON.stringify(errors)); await browser.close(); process.exit(1); }

// ── A2: research record via UI ───────────────────────────────────────────
await page.getByLabel("Research Vault", { exact: true }).click();
await page.waitForTimeout(1500);
// ensure the audit project is selected in this console's Project select
const projSelect = page.locator('select[aria-label="Project"]');
if (await projSelect.count()) {
  await projSelect.selectOption(audit.id);
  await page.waitForTimeout(1200);
}
await page.screenshot({ path: join(OUT, "wf-a3-research-vault.png"), fullPage: true });
// find the create/add button
const addBtn = page.getByRole("button", { name: /new|add|record|evidence/i }).first();
const btnText = await addBtn.innerText().catch(() => "none");
say(`A2 research add-button label: "${btnText.trim()}"`);
await addBtn.click();
await page.waitForTimeout(800);
await page.screenshot({ path: join(OUT, "wf-a4-research-modal.png") });

// fill the modal by placeholders/labels
const modal = page.locator(".modal-backdrop .modal-card").last();
await modal.locator("input").first().fill("Audit observation: students abandon apps with slow onboarding");
// source type select inside modal (app_review requires source name + quote)
const stSel = modal.locator("select").first();
if (await stSel.count()) await stSel.selectOption({ index: 1 });
await modal.locator("input").nth(1).fill("Google Play Store");
await modal.locator("textarea").nth(0).fill("App review excerpt: 'gave up after 3 minutes of signup'");
await modal.locator("textarea").nth(1).fill("5 of 12 recent reviews mention onboarding drop-off.");
await modal.locator("textarea").nth(2).fill("Possible friction in registration flow.");
// structured evidence JSON (4th textarea if present)
const tas = modal.locator("textarea");
if (await tas.count() >= 4) await tas.nth(3).fill('{"sample_size": 12, "dropoff_mentions": 5}');
await page.screenshot({ path: join(OUT, "wf-a5-research-filled.png") });
await modal.getByRole("button", { name: "Save Record" }).click();
await page.waitForTimeout(2000);
await page.screenshot({ path: join(OUT, "wf-a6-research-saved.png"), fullPage: true });

// verify via API that it persisted under the audit project
const research = await (await fetch(`${API}/projects/${audit.slug || audit.id}/research`)).json();
const recs = research.items || research.records || research || [];
say(`A2 research records for project: ${Array.isArray(recs) ? recs.length : JSON.stringify(recs).slice(0, 200)}`);

writeFileSync(join(OUT, "wf-a-log.json"), JSON.stringify({ auditProject: audit, researchCount: Array.isArray(recs) ? recs.length : null, errors }, null, 2));
say(`JS errors during A: ${errors.length}`);
errors.slice(0, 10).forEach((e) => say("  " + e.slice(0, 200)));
await browser.close();
