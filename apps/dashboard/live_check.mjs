import { chromium } from "@playwright/test";

const BASE = "http://localhost:5173";
const API = "http://localhost:8000";
const errors = [];
const browser = await chromium.launch();
const page = await browser.newPage();
page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });

await page.goto(BASE, { waitUntil: "networkidle" });
await page.waitForTimeout(1500);

// project switch via sidebar
await page.getByRole("button", { name: /Project Ledgerly/ }).click();
await page.waitForTimeout(1000);
await page.getByRole("button", { name: "Pipeline", exact: true }).click();
await page.waitForTimeout(1500);

const pipeText = await page.locator("main").innerText();
console.log("pipeline page ok:", /intelligence pipeline/i.test(pipeText));
console.log("shows cancelled run:", /cancelled/i.test(pipeText));
console.log("shows completed run:", /completed/i.test(pipeText));

// expand latest run steps
const btns = page.locator("main button").filter({ hasText: /step|detail|expand|run/i });
console.log("expand-ish buttons:", await btns.count());
const firstRun = page.locator("main").locator("text=/d4f81420|23a2a4f4|70d0d57b/").first();
if (await firstRun.count()) { await firstRun.click().catch(()=>{}); await page.waitForTimeout(800); }
const t2 = await page.locator("main").innerText();
console.log("step keys visible:", /validation|feasibility|monitoring/i.test(t2));

// capabilities/intelligence page shows ollama
await page.getByRole("button", { name: "Intelligence", exact: true }).click();
await page.waitForTimeout(1500);
const intelText = await page.locator("main").innerText();
console.log("intelligence page mentions ollama:", /ollama/i.test(intelText));
console.log("intelligence snippet:", intelText.slice(0,200).replace(/\n+/g," | "));

// back to Frenvi
await page.getByRole("button", { name: /Project Frenvi/ }).click();
await page.waitForTimeout(1000);
await page.getByRole("button", { name: "Pipeline", exact: true }).click();
await page.waitForTimeout(1200);
const fri = await page.locator("main").innerText();
console.log("frenvi runs visible:", /completed|cancelled/i.test(fri));

// isolation via API
const ids = await page.evaluate(async () => {
  const ps = await (await fetch("http://localhost:8000/api/v1/projects")).json();
  const f = ps.items.find(p=>p.slug==="frenvi-demo"), l = ps.items.find(p=>p.slug==="ledgerly-test");
  const fr = await (await fetch(`http://localhost:8000/api/v1/projects/${f.id}/intelligence-pipeline-runs?limit=1`)).json();
  const r = await fetch(`http://localhost:8000/api/v1/projects/${l.id}/intelligence-pipeline-runs/${fr.items[0].id}`);
  return r.status;
});
console.log("cross-project run fetch (expect 404):", ids);

console.log("JS errors:", errors.length ? errors.slice(0,8) : "none");
await browser.close();
