// F2 live verification part 3: evidence linker only.
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "audit-shots");
mkdirSync(OUT, { recursive: true });
const BASE = "http://localhost:5173";
const PROJECT = "Audit Test Workspace";

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));

await page.goto(BASE);
await page.waitForTimeout(1500);
await page.getByRole("button", { name: "Opportunities", exact: true }).click();
await page.waitForTimeout(1200);
const projSelect = page.locator("select[aria-label='Project']");
if (await projSelect.count()) await projSelect.selectOption({ label: PROJECT });
await page.waitForTimeout(1200);
await page.locator("div.cursor-pointer", { hasText: "Mock: employer self-serve" }).first().click();
await page.waitForTimeout(1500);
await page.getByRole("button", { name: /link|evidence|attach/i }).first().click();
await page.waitForSelector(".modal-backdrop select, .modal-card select", { timeout: 10000 });
const sel = page.locator(".modal-backdrop select, .modal-card select").first();
const opts = await sel.locator("option").all();
console.log("evidence options:", opts.length);
if (opts.length > 1) await sel.selectOption({ index: 1 });
await page.screenshot({ path: join(OUT, "f2-live-evidence.png") });
await page.getByRole("button", { name: "Attach Evidence", exact: true }).click();
await page.waitForTimeout(2000);
await page.screenshot({ path: join(OUT, "f2-live-evidence-done.png") });
const evOverlay = await page.locator(".modal-backdrop").isVisible().catch(() => false);
console.log("evidence modal closed after attach:", !evOverlay);
console.log("page errors:", errors.length ? errors.slice(0, 5) : "none");
await browser.close();
