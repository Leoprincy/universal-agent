// Workflow D: sandbox integration approval lifecycle — API setup + UI decisions.
import { chromium } from "playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots");
const BASE = "http://localhost:5173";
const API = "http://127.0.0.1:8000/api/v1";
const say = (m) => console.log(m);
const H = { "Content-Type": "application/json" };
const j = async (r) => r.json();

const projects = await (await fetch(`${API}/projects`)).json();
const audit = projects.items.find((p) => p.name === "Audit Test Workspace");
const PID = audit.id;

// setup: sandbox provider + credential + two pending actions
const provRes = await fetch(`${API}/projects/${PID}/integrations/providers`, { method: "POST", headers: H, body: JSON.stringify({ name: `audit-sandbox-${Date.now()}`, adapter_type: "sandbox", sandbox_only: true }) });
const prov = provRes.status === 201 ? await provRes.json() : (await (await fetch(`${API}/projects/${PID}/integrations/providers`)).json()).find((p) => p.name.startsWith("audit-sandbox"));
say(`provider: ${prov.id} type=${prov.adapter_type}`);
const cred = await fetch(`${API}/projects/${PID}/integrations/providers/${prov.id}/credential`, { method: "PUT", headers: H, body: JSON.stringify({ credential: "audit-secret-value" }) });
say(`credential PUT status: ${cred.status}`);
const actOk = await j(await fetch(`${API}/projects/${PID}/integrations/providers/${prov.id}/actions`, { method: "POST", headers: H, body: JSON.stringify({ action_type: "sandbox_action", payload: { probe: "approve-me" } }) }));
const actBad = await j(await fetch(`${API}/projects/${PID}/integrations/providers/${prov.id}/actions`, { method: "POST", headers: H, body: JSON.stringify({ action_type: "sandbox_action", payload: { probe: "reject-me" } }) }));
say(`actions: ${actOk.id}=${actOk.status}, ${actBad.id}=${actBad.status}`);

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on("pageerror", (e) => errors.push("PAGEERROR: " + e));
page.on("console", (m) => { if (m.type() === "error") errors.push("CONSOLE: " + m.text()); });
page.on("response", (r) => { if (r.status() >= 400) errors.push(`HTTP ${r.status()} ${r.url()}`); });

await page.goto(BASE, { waitUntil: "networkidle" });
await page.getByLabel("Integrations", { exact: true }).click();
await page.waitForTimeout(1500);
await page.screenshot({ path: join(OUT, "wf-d1-integrations.png"), fullPage: true });
// select audit project in console picker
const sel = page.locator("select").first();
await sel.selectOption({ label: "Audit Test Workspace" }).catch(async () => {
  await sel.selectOption(PID);
});
await page.waitForTimeout(2000);
await page.screenshot({ path: join(OUT, "wf-d2-actions.png"), fullPage: true });

// attempt execute BEFORE approval — should be rejected
const execBtns = page.getByRole("button", { name: /execute/i });
say(`execute buttons visible: ${await execBtns.count()}`);

// approve the "approve-me" action via UI (row containing its action id prefix)
const okRow = page.locator("tr", { hasText: actOk.id.slice(0, 8) });
const rowCount = await okRow.count();
say(`row for ok action found: ${rowCount}`);
if (rowCount) {
  await okRow.getByRole("button", { name: /approve/i }).click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: join(OUT, "wf-d3-approved.png"), fullPage: true });
}
// reject the other via UI
const badRow = page.locator("tr", { hasText: actBad.id.slice(0, 8) });
if (await badRow.count()) {
  await badRow.getByRole("button", { name: /reject/i }).click();
  await page.waitForTimeout(1500);
}
await page.screenshot({ path: join(OUT, "wf-d4-decisions.png"), fullPage: true });

// verify statuses via API
const act1 = await j(await fetch(`${API}/projects/${PID}/integrations/actions/${actOk.id}`));
const act2 = await j(await fetch(`${API}/projects/${PID}/integrations/actions/${actBad.id}`));
say(`after UI: ok=${act1.status} bad=${act2.status}`);

// execute approved action via UI
const okRow2 = page.locator("tr", { hasText: actOk.id.slice(0, 8) });
if (await okRow2.count()) {
  const ex = okRow2.getByRole("button", { name: /execute/i });
  if (await ex.count()) { await ex.click(); await page.waitForTimeout(2500); say("execute clicked via UI"); }
}
const act1b = await j(await fetch(`${API}/projects/${PID}/integrations/actions/${actOk.id}`));
say(`final ok action: ${act1b.status}`);
const events = await j(await fetch(`${API}/projects/${PID}/integrations/actions/${actOk.id}/events`));
say(`events: ${JSON.stringify(events).slice(0, 400)}`);

// negative check: try executing the REJECTED action via API — must fail
const rejExec = await fetch(`${API}/projects/${PID}/integrations/actions/${actBad.id}/execute`, { method: "POST", headers: H });
say(`execute rejected action -> HTTP ${rejExec.status}: ${(await rejExec.text()).slice(0, 160)}`);

say(`JS errors: ${errors.length}`);
errors.slice(0, 8).forEach((e) => say("  " + e.slice(0, 180)));
writeFileSync(join(OUT, "wf-d-log.json"), JSON.stringify({ actOk: act1b, actBad: act2, events, errors }, null, 2));
await browser.close();
