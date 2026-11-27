// F2 live verification: strategy opportunity linker (fresh eligible opp).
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
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });

await page.goto(BASE);
await page.waitForTimeout(1500);
await page.getByRole("button", { name: "Strategy & Goals", exact: true }).click();
await page.locator("select").first().selectOption({ label: PROJECT });
await page.waitForTimeout(1500);
await page.getByRole("button", { name: "View details" }).first().click();
await page.waitForTimeout(1200);
const drawer = page.locator(".drawer-panel");
await drawer.getByRole("button", { name: /Linked Opps/i }).click();
await page.waitForTimeout(1000);
await drawer.getByRole("button", { name: /Link opportunity/i }).first().click();
await page.waitForSelector(".opp-linker-item", { timeout: 15000 });
const itemCount = await page.locator(".opp-linker-item").count();
console.log("linker items:", itemCount);
await page.locator(".opp-linker-item").first().locator("input[type='checkbox']").check();
await page.screenshot({ path: join(OUT, "f2-live-linker.png") });
await page.locator(".modal-overlay").getByRole("button", { name: /Link \d* ?opportunit/i }).click();
await page.waitForTimeout(2000);
await page.screenshot({ path: join(OUT, "f2-live-linker-done.png") });
// reopen to verify linked opp no longer appears / list state sane
await drawer.getByRole("button", { name: /Link opportunity/i }).first().click();
await page.waitForTimeout(1500);
const afterCount = await page.locator(".opp-linker-item").count();
console.log("linker items after link:", afterCount);
await page.screenshot({ path: join(OUT, "f2-live-linker-reopen.png") });
console.log("errors:", errors.length ? errors.slice(0, 5) : "none");
await browser.close();
