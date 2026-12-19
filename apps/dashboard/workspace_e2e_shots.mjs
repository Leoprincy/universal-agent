// One-off browser verification for the Agent Workspace page.
// Drives http://localhost:8080, selects the Frenvi project, sends 10 real
// requests through the chat UI and captures screenshots.
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const OUT = new URL("./workspace-shots/", import.meta.url).pathname
  .replace(/^\/([A-Za-z]:)/, "$1");
mkdirSync(OUT, { recursive: true });

const REQUESTS = [
  "/prospects",
  "show prospects above score 70",
  "/research",
  "/pipeline",
  "/jobs",
  "/approvals",
  "what is waiting for approval?",
  "/files",
  "read sample_prospects.csv",
  "/remember Q4 launch target is mid-October",
  "why was that job blocked?",
  "/summary",
];

const shot = async (page, name) => {
  await page.screenshot({ path: `${OUT}${name}.png`, fullPage: false });
  console.log("shot:", name);
};

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1600, height: 950 } });
page.on("console", m => { if (m.type() === "error") console.log("console.err:", m.text()); });
page.on("pageerror", e => console.log("pageerror:", e.message));

await page.goto("http://localhost:8080", { waitUntil: "networkidle" });
await shot(page, "01-home");

// Select Frenvi in the sidebar project list, then open Workspace.
const frenvi = page.locator("text=Frenvi").first();
if (await frenvi.count()) { await frenvi.click(); await page.waitForTimeout(800); }
await page.locator("nav, aside, .sidebar").first();
await page.getByText("Workspace", { exact: true }).first().click();
await page.waitForTimeout(1200);
await shot(page, "02-workspace-empty");

const input = page.locator('input[placeholder*="Ask UGA"]');
const sendBtn = page.getByRole("button", { name: "Send" });

for (const [i, req] of REQUESTS.entries()) {
  await input.fill(req);
  await sendBtn.click();
  // Wait for the busy indicator to clear (or timeout).
  await page.waitForFunction(() => !document.body.textContent?.includes("Working…"),
    { timeout: 30000 }).catch(() => console.log(`timeout waiting for reply on: ${req}`));
  await page.waitForTimeout(600);
  console.log(`sent ${i + 1}: ${req}`);
  if (i === 0) await shot(page, "03-prospects-table");
  if (req === "read sample_prospects.csv") await shot(page, "04-file-read");
  if (req === "/approvals") await shot(page, "05-approvals");
  if (req.startsWith("/remember")) await shot(page, "06-memory");
}
await shot(page, "07-final");

// Error state: ask for a file that does not exist.
await input.fill("read does_not_exist.csv");
await sendBtn.click();
await page.waitForFunction(() => !document.body.textContent?.includes("Working…"),
  { timeout: 30000 }).catch(() => {});
await page.waitForTimeout(600);
await shot(page, "08-error-state");

await browser.close();
console.log("DONE");
