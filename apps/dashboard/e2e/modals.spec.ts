import { expect, test } from "@playwright/test";

const API = "http://localhost:8010";
const KEY = { "X-API-Key": "e2e-dummy-key", "Content-Type": "application/json" };

async function api(request: import("@playwright/test").APIRequestContext, method: string, path: string, data?: unknown) {
  const r = await request.fetch(`${API}/api/v1${path}`, { method, headers: KEY, data });
  return r;
}

async function setup(request: import("@playwright/test").APIRequestContext) {
  const name = `E2E Modals ${Date.now()}`;
  const proj = await api(request, "POST", "/projects", { name });
  expect(proj.status()).toBe(201);
  const pid = (await proj.json()).id as string;
  const strat = await api(request, "POST", `/projects/${pid}/strategies`, {
    name: "Modal Test Strategy",
    strategic_vision: "Test vision",
    target_audience: "Testers",
    time_horizon: "medium_term",
  });
  expect(strat.status()).toBe(201);
  const sid = (await strat.json()).id as string;
  const opp = await api(request, "POST", `/projects/${pid}/opportunities`, {
    title: "Modal Test Opportunity",
    problem_statement: "Test problem",
    hypothesis: "Test hypothesis",
    proposed_mechanism: "Test mechanism",
    target_audience: "Testers",
    category: "acquisition",
  });
  expect(opp.status()).toBe(201);
  const oppId = (await opp.json()).id as string;
  // draft strategies can only link in_review/approved opportunities — move it forward
  const trans = await api(request, "POST", `/projects/${pid}/opportunities/${oppId}/transition`, { status: "in_review" });
  expect(trans.status()).toBe(200);
  const research = await api(request, "POST", `/projects/${pid}/research`, {
    title: "Modal Test Evidence",
    source_type: "manual_observation",
    observation_summary: "Observed test evidence",
  });
  expect(research.status()).toBe(201);
  const rid = (await research.json()).id as string;
  return { name, pid, sid, oppId, rid };
}

async function openStrategyDrawer(page: import("@playwright/test").Page, projectName: string) {
  await page.getByRole("button", { name: "Strategy & Goals", exact: true }).click();
  await page.locator("select").first().selectOption({ label: projectName });
  await page.waitForTimeout(1200);
  await page.getByRole("button", { name: "View details" }).first().click();
  await page.waitForTimeout(1200);
}

test("F2: goal editor + progress modals are clickable above the drawer", async ({ page, request }) => {
  const { name, pid, sid } = await setup(request);
  await page.goto("/");
  await openStrategyDrawer(page, name);

  // Goals & KRs tab → Add goal (GoalEditorModal inside drawer)
  await page.getByRole("button", { name: /Goals & KRs/i }).click();
  await page.getByRole("button", { name: /Add goal/i }).click();
  await expect(page.locator("#goal-name")).toBeVisible();
  await page.fill("#goal-name", "Modal regression goal");
  await page.fill("#goal-metric-name", "Signups");
  await page.fill("#goal-metric-unit", "users");
  await page.fill("#goal-baseline", "5");
  await page.fill("#goal-target", "50");
  await page.screenshot({ path: "test-results/f2-goal-form.png" });
  // The actual regression: submit must be clickable (was blocked by drawer backdrop)
  await page.getByRole("button", { name: "Create goal" }).click();
  await expect(page.getByText("Modal regression goal")).toBeVisible({ timeout: 10_000 });

  // Edit goal via UI
  await page.getByRole("button", { name: /edit/i }).first().click();
  await expect(page.locator("#goal-name")).toBeVisible();
  await page.fill("#goal-name", "Modal regression goal v2");
  await page.getByRole("button", { name: /Save changes|Create goal/ }).click();
  await expect(page.getByText("Modal regression goal v2")).toBeVisible({ timeout: 10_000 });

  // Record progress via GoalProgressModal
  await page.getByRole("button", { name: /progress|check-?in/i }).first().click();
  const progressInput = page.locator("input[type='number'], input[inputmode='decimal']").first();
  if (await progressInput.count()) {
    await progressInput.fill("20");
    await page.getByRole("button", { name: /record|save|submit|update/i }).last().click();
    await page.waitForTimeout(1500);
  }
  await page.screenshot({ path: "test-results/f2-goal-progress.png", fullPage: true });

  // verify goal persisted via API
  const goals = await api(request, "GET", `/projects/${pid}/strategies/${sid}/goals`);
  const gl = await goals.json();
  expect(gl.some((g: { name: string }) => g.name === "Modal regression goal v2")).toBe(true);
});

test("F2: strategy opportunity linker modal is clickable", async ({ page, request }) => {
  const { name, pid } = await setup(request);
  await page.goto("/");
  await openStrategyDrawer(page, name);
  const drawer = page.locator(".drawer-panel");
  await drawer.getByRole("button", { name: /Linked Opps/i }).first().click();
  await page.waitForTimeout(800);
  await page.getByRole("button", { name: /Link opportunity/i }).click();
  await page.waitForTimeout(800);
  // linker modal must be visible; wait for opportunity rows then check one
  await expect(page.locator(".modal-overlay").first()).toBeVisible({ timeout: 10_000 });
  const oppItem = page.locator(".opp-linker-item").first();
  await expect(oppItem).toBeVisible({ timeout: 15_000 });
  await oppItem.locator("input[type='checkbox']").check();
  await page.screenshot({ path: "test-results/f2-linker.png" });
  await page.locator(".modal-overlay").getByRole("button", { name: /Link \d* ?opportunit/i }).click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: "test-results/f2-linker-done.png", fullPage: true });
});

test("F2: evidence linker modal is clickable", async ({ page, request }) => {
  const { name, pid, oppId, rid } = await setup(request);
  await page.goto("/");
  await page.getByRole("button", { name: "Opportunities", exact: true }).click();
  await page.waitForTimeout(800);
  const projSelect = page.locator("select[aria-label='Project']");
  if (await projSelect.count()) await projSelect.selectOption({ label: name });
  await page.waitForTimeout(1200);
  // open the opportunity drawer via its card
  await page.locator("div.cursor-pointer", { hasText: "Modal Test Opportunity" }).first().click();
  await page.waitForTimeout(1500);
  const linkBtn = page.getByRole("button", { name: /link|evidence|attach/i }).first();
  await expect(linkBtn).toBeVisible({ timeout: 10_000 });
  await linkBtn.click();
  await page.waitForTimeout(1000);
  // EvidenceLinkerModal: pick the research record in the select, then Attach
  const evSelect = page.locator(".modal-card select, .modal-overlay select, .modal-backdrop select").first();
  await expect(evSelect).toBeVisible({ timeout: 10_000 });
  await evSelect.selectOption({ value: rid });
  await page.screenshot({ path: "test-results/f2-evidence-linker.png" });
  await page.getByRole("button", { name: "Attach Evidence", exact: true }).click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: "test-results/f2-evidence-done.png", fullPage: true });
});
