import { expect, test } from "@playwright/test";
import { AxeBuilder } from "@axe-core/playwright";

// axe scans run on every configured browser project; violations of
// "serious" or "critical" impact fail the test.
const PAGES = [
  "Admin",
  "Projects",
  "Research Vault",
  "Opportunities",
  "Strategy & Goals",
  "Experiments",
  "Learnings",
  "Jobs",
  "Integrations",
  "Agent Activity",
];

for (const nav of PAGES) {
  test(`axe: ${nav} page has no serious/critical violations`, async ({ page }) => {
    await page.goto("/");
    await expect(page.getByText("All systems operational")).toBeVisible({ timeout: 20_000 });
    if (nav !== "Admin") {
      await page.getByRole("button", { name: nav, exact: true }).click();
      await page.waitForTimeout(600); // let console fetches settle
    }
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    const blocking = results.violations.filter(
      (v) => v.impact === "serious" || v.impact === "critical",
    );
    expect(
      blocking,
      blocking.map((v) => `${v.id}: ${v.help} (${v.nodes.length} nodes)`).join("\n"),
    ).toEqual([]);
  });
}

test("keyboard: nav buttons are focusable and activatable", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("All systems operational")).toBeVisible({ timeout: 20_000 });
  const jobsBtn = page.getByRole("button", { name: "Jobs", exact: true });
  await jobsBtn.focus();
  await expect(jobsBtn).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(jobsBtn).toHaveAttribute("aria-current", "page");
});
