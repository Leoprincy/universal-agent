import { expect, test } from "@playwright/test";

test("dashboard loads, shows healthy status and navigation", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("All systems operational")).toBeVisible({ timeout: 20_000 });
  for (const label of ["Admin", "Projects", "Research Vault", "Opportunities", "Jobs", "Integrations", "Settings"]) {
    await expect(page.getByRole("button", { name: label, exact: true })).toBeVisible();
  }
});

test("unauthenticated API request is rejected with 401", async ({ request }) => {
  const res = await request.get("http://localhost:8010/api/v1/projects");
  expect(res.status()).toBe(401);
});

test("authenticated API request succeeds with the configured key", async ({ request }) => {
  const res = await request.get("http://localhost:8010/api/v1/projects", {
    headers: { "X-API-Key": "e2e-dummy-key" },
  });
  expect(res.status()).toBe(200);
  const body = await res.json();
  expect(body).toHaveProperty("items");
});
