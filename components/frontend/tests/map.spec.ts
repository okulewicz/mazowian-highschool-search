import { expect, test } from "@playwright/test";

test("map and point-to-point routing work with the local fixtures", async ({ page }) => {
  const tiles = page.waitForResponse(
    (response) => /\/tiles\/(?:versions\/[0-9a-f]{64}\/)?map\.pmtiles$/.test(new URL(response.url()).pathname) && response.status() === 206,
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

test("uses a versioned archive and renders labels without remote glyphs", async ({ page }) => {
  const requests: string[] = [];
  await page.addInitScript(() => {
    const original = OffscreenCanvasRenderingContext2D.prototype.fillText;
    OffscreenCanvasRenderingContext2D.prototype.fillText = function (text, ...args) {
      (window as unknown as { glyphs: string[] }).glyphs ??= [];
      (window as unknown as { glyphs: string[] }).glyphs.push(text);
      return original.call(this, text, ...args);
    };
  });
  page.on("request", (request) => requests.push(request.url()));
  const archive = page.waitForResponse((response) =>
    /\/tiles\/versions\/[0-9a-f]{64}\/map\.pmtiles$/.test(new URL(response.url()).pathname) && response.status() === 206,
  );
  const script = page.waitForResponse((response) => /\/assets\/.*\.js$/.test(new URL(response.url()).pathname));
  const manifest = page.waitForResponse((response) => new URL(response.url()).pathname === "/tiles/manifest.json");
  const start = Date.now();
  const html = await page.goto("/");
  expect(html?.headers()["cache-control"]).toContain("no-store");
  expect((await manifest).headers()["cache-control"]).toContain("no-store");
  const scriptHeaders = (await script).headers();
  expect(scriptHeaders["cache-control"]).toContain("immutable");
  expect(scriptHeaders["content-encoding"]).toBe("gzip");
  const response = await archive;
  expect(new URL(response.url()).searchParams.get("sha256")).toMatch(/^[0-9a-f]{64}$/);
  expect(response.headers()["cache-control"]).toContain("immutable");
  await expect.poll(() => page.evaluate(() => (window as unknown as { glyphs?: string[] }).glyphs ?? [])).toContain("Ł");
  console.log(`Synthetic fixture: archive response ${response.request().timing().responseEnd.toFixed(0)} ms; local label ${Date.now() - start} ms after navigation`);
  expect(requests.filter((url) => /glyphs|fonts/i.test(url))).toEqual([]);
  await expect(page.locator("#map-status")).toBeEmpty();
});

test("warns and uses the uncached current archive if the manifest is invalid", async ({ page }) => {
  await page.route("**/tiles/manifest.json", (route) => route.fulfill({ json: { version: "wrong" } }));
  const archive = page.waitForResponse((response) =>
    new URL(response.url()).pathname === "/tiles/map.pmtiles" && response.status() === 206,
  );
  await page.goto("/");
  expect((await archive).headers()["cache-control"]).toContain("no-store");
  await expect(page.locator("#map-status")).toContainText("Nie można sprawdzić wersji mapy");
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
