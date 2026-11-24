import { expect, test } from "@playwright/test";

test("dashboard shows offline state when backend is unreachable", async ({ page }) => {
  // abort all API calls before the app boots
  await page.route("**/api/v1/**", (route) => route.abort());
  await page.goto("/");
  await expect(page.getByText("API unavailable")).toBeVisible({ timeout: 20_000 });
});

test("slow backend still renders once responses arrive", async ({ page }) => {
  await page.route("**/api/v1/health", async (route) => {
    await new Promise((r) => setTimeout(r, 800));
    await route.continue();
  });
  await page.goto("/");
  await expect(page.getByText("All systems operational")).toBeVisible({ timeout: 20_000 });
});
