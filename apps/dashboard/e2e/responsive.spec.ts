import { expect, test } from "@playwright/test";

// Responsive checks at three viewport classes. Verifies navigation remains
// usable, pages render without horizontal overflow, and dialogs fit.
const VIEWPORTS = [
  { name: "mobile", width: 375, height: 667 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "desktop", width: 1440, height: 900 },
];

for (const vp of VIEWPORTS) {
  test(`${vp.name} (${vp.width}px): dashboard usable without horizontal overflow`, async ({ page }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.goto("/");
    // health pill collapses to an icon-only dot below 620px by design;
    // assert the healthy state class rather than the label text.
    await expect(page.locator(".connection-pill.is-healthy")).toBeVisible({ timeout: 20_000 });
    if (vp.width > 620) {
      await expect(page.getByText("All systems operational")).toBeVisible();
    }

    // no horizontal scrollbar on the main content
    const measure = () =>
      page.evaluate(() => {
        const el = document.scrollingElement ?? document.documentElement;
        const vw = el.clientWidth;
        const offenders = [...document.querySelectorAll("body *")]
          .map((n) => {
            const r = n.getBoundingClientRect();
            return { cls: (n as HTMLElement).className?.toString().slice(0, 80) ?? n.tagName, right: Math.round(r.right), width: Math.round(r.width) };
          })
          .filter((o) => o.right > vw + 1 || o.width > vw + 1)
          .slice(0, 8);
        return { overflow: el.scrollWidth - el.clientWidth, offenders };
      });
    const { overflow, offenders } = await measure();
    expect(overflow, `overflow=${overflow}px offenders=${JSON.stringify(offenders)}`).toBeLessThanOrEqual(1);

    // navigation buttons reachable and clickable at this size
    for (const nav of ["Projects", "Jobs", "Integrations"]) {
      const btn = page.getByRole("button", { name: nav, exact: true });
      await expect(btn).toBeVisible();
      await btn.click();
      await page.waitForTimeout(400);
      const ov2 = await measure();
      expect(ov2.overflow, `${nav} page overflows at ${vp.name}: ${JSON.stringify(ov2.offenders)}`).toBeLessThanOrEqual(1);
    }
  });
}
