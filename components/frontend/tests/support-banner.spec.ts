import { expect, test } from "@playwright/test";

const link = ".support-banner a";

test.describe("desktop support nudge", () => {
  test.use({ viewport: { width: 1280, height: 800 } });

  test("highlights the link once after 100 s", async ({ page }) => {
    await page.clock.install();
    await page.goto("/");
    await page.clock.fastForward(99_000);
    await expect(page.locator(`${link}.nudge`)).toHaveCount(0);
    await page.clock.fastForward(2_000);
    await expect(page.locator(`${link}.nudge`)).toHaveCount(1);
    await expect(page.locator(".nudge-arrow")).toHaveCount(1);
    await page.clock.fastForward(300_000);
    await expect(page.locator(`${link}.nudge`)).toHaveCount(0);
    await expect(page.locator(".nudge-arrow")).toHaveCount(0);
  });

  test("a click is remembered and suppresses the cue", async ({ page }) => {
    await page.route("https://buycoffee.to/**", (route) => route.fulfill({ body: "ok" }));
    await page.clock.install();
    await page.goto("/");
    await page.evaluate(() => document.querySelector(".support-banner a")?.removeAttribute("target"));
    await page.locator(link).click();
    await page.goto("/");
    await page.clock.fastForward(110_000);
    await expect(page.locator(`${link}.nudge`)).toHaveCount(0);
  });

  test("does not repeat after a reload in the same tab", async ({ page }) => {
    await page.clock.install();
    await page.goto("/");
    await page.clock.fastForward(101_000);
    await expect(page.locator(`${link}.nudge`)).toHaveCount(1);
    await page.reload();
    await page.clock.fastForward(110_000);
    await expect(page.locator(`${link}.nudge`)).toHaveCount(0);
  });

  test("waits for the tab to become visible", async ({ page }) => {
    await page.clock.install();
    await page.goto("/");
    await page.evaluate(() => {
      Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
    });
    await page.clock.fastForward(101_000);
    await expect(page.locator(`${link}.nudge`)).toHaveCount(0);
    await page.evaluate(() => {
      Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await expect(page.locator(`${link}.nudge`)).toHaveCount(1);
  });

  test("respects reduced motion", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.clock.install();
    await page.goto("/");
    await page.clock.fastForward(110_000);
    await expect(page.locator(`${link}.nudge`)).toHaveCount(0);
  });
});

test.describe("mobile support bar", () => {
  test.use({ viewport: { width: 390, height: 800 } });

  test("slides away when scrolling down and returns when scrolling up", async ({ page }) => {
    await page.goto("/");
    await page.evaluate(() => { document.body.style.minHeight = "3000px"; });
    const banner = page.locator(".support-banner");
    await expect(banner).toHaveCSS("position", "sticky");
    await page.evaluate(() => window.scrollTo(0, 600));
    await expect(banner).toHaveClass(/support-hidden/);
    await page.evaluate(() => window.scrollTo(0, 300));
    await expect(banner).not.toHaveClass(/support-hidden/);
  });

  test("keyboard focus reveals a hidden bar", async ({ page }) => {
    await page.goto("/");
    await page.evaluate(() => { document.body.style.minHeight = "3000px"; });
    const banner = page.locator(".support-banner");
    await page.evaluate(() => window.scrollTo(0, 600));
    await expect(banner).toHaveClass(/support-hidden/);
    await page.locator(link).focus();
    await expect(banner).not.toHaveClass(/support-hidden/);
  });

  test("never runs the desktop cue", async ({ page }) => {
    await page.clock.install();
    await page.goto("/");
    await page.clock.fastForward(110_000);
    await expect(page.locator(`${link}.nudge`)).toHaveCount(0);
  });
});
