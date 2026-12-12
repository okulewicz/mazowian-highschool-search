import { expect, test } from "@playwright/test";

test("map and point-to-point routing work with the local fixtures", async ({ page }) => {
  const tiles = page.waitForResponse(
    (response) => response.url().includes("/tiles/map.pmtiles") && response.status() === 206,
  );
  await page.goto("/");
  await tiles;
  const map = page.locator("#map canvas");
  await expect(map).toBeVisible();
  await map.click({ position: { x: 100, y: 100 } });
  await expect(page.locator("#from-lat")).not.toHaveValue("");
  await map.click({ position: { x: 200, y: 100 } });
  await expect(page.locator("#to-lat")).not.toHaveValue("");

  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21.0");
  await page.locator("#to-lat").fill("52.23");
  await page.locator("#to-lon").fill("21.01");
  await page.locator("#mode").selectOption("walk");
  await page.locator("#departure").fill("2026-12-14T07:55");
  await page.getByRole("button", { name: "Wyznacz trasę" }).click();
  await expect(page.getByRole("status")).toContainText(/Czas podróży: \d+ min/);
  await expect(page.locator("#legs li").first()).toBeVisible();
  await expect(page.getByText("Współrzędne są wysyłane", { exact: false })).toBeVisible();
  await expect(page.locator("#schedule-validity")).toContainText("fixture-wkd");
  await expect(page.locator("#schedule-validity")).toContainText("fixture-city");
  await page.getByText("Źródła i atrybucje danych").click();
  await expect(page.locator("#sources")).toContainText("fixture");
  await expect(page.locator("#sources")).toContainText("Fixture Author");
});

test("reports no connection returned by routing", async ({ page }) => {
  await page.route("**/otp/gtfs/v1", (route) => route.fulfill({
    json: { data: { planConnection: { edges: [] } } },
  }));
  await page.goto("/");
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21");
  await page.locator("#to-lat").fill("52.23");
  await page.locator("#to-lon").fill("21.01");
  await page.getByRole("button", { name: "Wyznacz trasę" }).click();
  await expect(page.getByRole("status")).toContainText("Nie znaleziono trasy");
});

test("labels a walking-only fallback when transit is unavailable", async ({ page }) => {
  await page.route("**/otp/gtfs/v1", (route) => route.fulfill({ json: {
    data: { planConnection: { edges: [{ node: {
      start: "2026-12-14T07:55:00Z", end: "2026-12-14T08:05:00Z",
      legs: [{ mode: "WALK", from: { name: "A" }, to: { name: "B" }, route: null, legGeometry: null }],
    } }] } },
  } }));
  await page.goto("/");
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21");
  await page.locator("#to-lat").fill("52.23");
  await page.locator("#to-lon").fill("21.01");
  await page.getByRole("button", { name: "Wyznacz trasę" }).click();
  await expect(page.getByRole("status")).toContainText("pokazuję trasę pieszą");
});

test("ranks returned transit routes against the selected departure", async ({ page }) => {
  await page.route("**/otp/gtfs/v1", (route) => route.fulfill({ json: {
    data: { planConnection: { edges: [
      { node: { start: "2030-01-01T08:30:00Z", end: "2030-01-01T09:00:00Z", generalizedCost: 1000,
        legs: [{ mode: "BUS", from: { name: "A" }, to: { name: "B" }, route: { shortName: "later" } }] } },
      { node: { start: "2030-01-01T08:00:00Z", end: "2030-01-01T09:00:00Z", generalizedCost: 1500,
        legs: [{ mode: "BUS", from: { name: "A" }, to: { name: "B" }, route: { shortName: "earlier" } }] } },
    ] } },
  } }));
  await page.goto("/");
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21");
  await page.locator("#to-lat").fill("52.23");
  await page.locator("#to-lon").fill("21.01");
  await page.locator("#mode").selectOption("transit");
  await page.locator("#departure").fill("2030-01-01T08:00");
  await page.getByRole("button", { name: "Wyznacz trasę" }).click();
  await expect(page.locator("#legs")).toContainText("earlier");
});

test("finds separate rail and city bus services in the fixture graph", async ({ page }) => {
  await page.goto("/");
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21");
  await page.locator("#to-lat").fill("52.23");
  await page.locator("#to-lon").fill("21.01");
  await page.locator("#mode").selectOption("transit");
  for (const [departure, route] of [["2026-12-14T07:55", "RAIL"], ["2026-12-14T08:55", "BUS"]]) {
    await page.locator("#departure").fill(departure);
    await page.getByRole("button", { name: "Wyznacz trasę" }).click();
    await expect(page.locator("#legs")).toContainText(route);
  }
});

test("reports an unavailable routing service", async ({ page }) => {
  await page.route("**/otp/gtfs/v1", (route) => route.fulfill({ status: 503 }));
  await page.goto("/");
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21");
  await page.locator("#to-lat").fill("52.23");
  await page.locator("#to-lon").fill("21.01");
  await page.getByRole("button", { name: "Wyznacz trasę" }).click();
  await expect(page.getByRole("status")).toContainText("niedostępny");
});
