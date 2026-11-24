import { expect, test } from "@playwright/test";

const API = "http://localhost:8010";
const KEY = { "X-API-Key": "e2e-dummy-key" };

test("project creation via UI persists to the backend", async ({ page, request }) => {
  const name = `E2E Project ${Date.now()}`;
  await page.goto("/");
  await expect(page.getByText("All systems operational")).toBeVisible({ timeout: 20_000 });

  await page.getByRole("button", { name: "Projects", exact: true }).click();
  await page.getByRole("button", { name: /New project/i }).first().click();
  await page.locator("#proj-name").fill(name);
  await page.getByRole("button", { name: /Create project|Save/i }).last().click();

  // project appears in the UI list
  await expect(page.getByText(name)).toBeVisible({ timeout: 10_000 });

  // and persists server-side
  const res = await request.get(`${API}/api/v1/projects`, { headers: KEY });
  const body = await res.json();
  expect(body.items.some((p: { name: string }) => p.name === name)).toBe(true);

  // survives a full page reload (real persistence, not local state)
  await page.reload();
  await page.getByRole("button", { name: "Projects", exact: true }).click();
  await expect(page.getByText(name)).toBeVisible({ timeout: 10_000 });
});

test("project-scoped consoles load for the selected project", async ({ page, request }) => {
  // ensure at least one project exists
  const list = await (await request.get(`${API}/api/v1/projects`, { headers: KEY })).json();
  test.skip(list.items.length === 0, "no projects in e2e db");
  const pid = list.items[0].id;

  await page.goto("/");
  await expect(page.getByText("All systems operational")).toBeVisible({ timeout: 20_000 });

  for (const nav of ["Jobs", "Research Vault", "Opportunities", "Strategy & Goals", "Experiments", "Learnings", "Integrations"]) {
    await page.getByRole("button", { name: nav, exact: true }).click();
    // console renders without an error boundary/crash — wait for network idle-ish
    await page.waitForTimeout(400);
    await expect(page.locator("body")).not.toContainText("Unhandled");
  }

  // jobs API for this project returns a well-formed response
  const jobs = await request.get(`${API}/api/v1/projects/${pid}/jobs`, { headers: KEY });
  expect(jobs.status()).toBe(200);
});

test("cross-project isolation: project B cannot see project A jobs", async ({ request }) => {
  const mk = async (n: string) => {
    const r = await request.post(`${API}/api/v1/projects`, {
      headers: { ...KEY, "Content-Type": "application/json" },
      data: { name: n },
    });
    expect(r.status()).toBe(201);
    return (await r.json()).id as string;
  };
  const a = await mk(`Iso A ${Date.now()}`);
  const b = await mk(`Iso B ${Date.now()}`);

  // create a job in project A via API
  const j = await request.post(`${API}/api/v1/projects/${a}/jobs`, {
    headers: { ...KEY, "Content-Type": "application/json" },
    data: { job_type: "e2e.noop", payload: {} },
  });
  expect(j.status()).toBe(201);
  const jobId = (await j.json()).id as string;

  // project B's job list must not contain A's job
  const bj = await (await request.get(`${API}/api/v1/projects/${b}/jobs`, { headers: KEY })).json();
  expect(bj.items.find((x: { id: string }) => x.id === jobId)).toBeUndefined();
});
