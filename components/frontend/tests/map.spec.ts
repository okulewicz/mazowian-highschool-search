import { expect, test } from "@playwright/test";
import { createHash, randomBytes } from "node:crypto";
import { mkdir, readFile, readlink, rename, rm, symlink, writeFile } from "node:fs/promises";
import { join } from "node:path";
import type { Page } from "@playwright/test";

// The point A/B coordinate fields live in a collapsible panel; opening it is idempotent.
const openRoutePanel = (page: Page) => page.locator("#route-panel").evaluate((element) => { (element as HTMLDetailsElement).open = true; });

test.beforeEach(async ({ page }) => {
  await page.route("**/sources/manifest.json", (route) => route.fulfill({ json: { sources: [
    { kind: "static-gtfs", id: "warsaw", service_valid_from: "2026-12-14", service_valid_to: "2027-01-11" },
    { kind: "static-gtfs", id: "fixture-wkd", attribution: "Fixture Author", service_valid_to: "2027-01-11" },
    { kind: "static-gtfs", id: "fixture-city", attribution: "Fixture Author", service_valid_to: "2027-01-11" },
  ] } }));
});

test("map and point-to-point routing work with the local fixtures", async ({ page }) => {
  const tiles = page.waitForResponse(
    (response) => /\/tiles\/(?:versions\/[0-9a-f]{64}\/)?map\.pmtiles$/.test(new URL(response.url()).pathname) && response.status() === 206,
  );
  await page.goto("/");
  const fundingLink = page.getByRole("link", { name: "Wesprzyj projekt" });
  await expect(fundingLink).toHaveAttribute("href", "https://buycoffee.to/okulewicz");
  await expect(fundingLink).toHaveAttribute("target", "_blank");
  await expect(fundingLink).toHaveAttribute("rel", "noopener noreferrer");
  const legend = page.locator('[aria-label="Legenda mapy"]');
  await expect(legend).toContainText("szkoła z listy");
  await expect(legend).toContainText("przystanek (OSM)");
  await expect(legend).not.toContainText("szkoła (OSM)");
  await expect(page.locator(".swatch.school")).toHaveCount(0);
  await tiles;
  const map = page.locator("#map canvas");
  await expect(map).toBeVisible();
  await map.click({ position: { x: 100, y: 100 } });
  await expect(page.locator("#from-lat")).not.toHaveValue("");
  await map.click({ position: { x: 200, y: 100 } });
  await expect(page.locator("#to-lat")).not.toHaveValue("");

  await openRoutePanel(page);
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21.0");
  await page.locator("#to-lat").fill("52.23");
  await page.locator("#to-lon").fill("21.01");
  await page.locator("#mode").selectOption("walk");
  await page.locator("#arrival").fill("07:55");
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

test("renders stop labels without OSM school labels from the synthetic tiles", async ({ page }) => {
  await page.addInitScript(() => {
    const original = OffscreenCanvasRenderingContext2D.prototype.fillText;
    OffscreenCanvasRenderingContext2D.prototype.fillText = function (text, ...args) {
      (window as unknown as { glyphs: string[] }).glyphs ??= [];
      (window as unknown as { glyphs: string[] }).glyphs.push(text);
      return original.call(this, text, ...args);
    };
  });
  await page.goto("/");
  const map = page.locator("#map canvas");
  await expect(map).toBeVisible();
  for (let zoom = 0; zoom < 7; zoom++) {
    await page.getByRole("button", { name: "Zoom in" }).click();
    await page.waitForTimeout(400);
  }
  const glyphs = () => page.evaluate(() => (window as unknown as { glyphs?: string[] }).glyphs ?? []);
  await expect.poll(glyphs).toContain("P");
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

test("reuses cached ranges and fetches the new archive when the version changes", async ({ page, context }) => {
  const root = process.env.TILE_TEST_ROOT;
  test.skip(!root, "Requires the isolated synthetic tile volume");
  // Playwright routing disables the browser HTTP cache.
  await page.unroute("**/sources/manifest.json");
  const current = join(root!, "current");
  const originalTarget = await readlink(current);
  const original = JSON.parse(await readFile(join(current, "manifest.json"), "utf8"));
  const version = randomBytes(32).toString("hex");
  const versionDir = join(root!, "versions", version);
  const nextLink = join(root!, `.current-test-${version}`);
  const responses: { url: string; cached: boolean }[] = [];
  const session = await context.newCDPSession(page);
  await session.send("Network.enable");
  session.on("Network.responseReceived", ({ response }) => {
    if (response.url.includes("/tiles/versions/") && response.url.includes("/map.pmtiles")) {
      responses.push({ url: response.url, cached: response.fromDiskCache });
    }
  });
  try {
    await mkdir(versionDir);
    const archive = Buffer.concat([await readFile(join(current, "map.pmtiles")), Buffer.from("new fixture version")]);
    const checksum = createHash("sha256").update(archive).digest("hex");
    await writeFile(join(versionDir, "map.pmtiles"), archive);
    await writeFile(join(versionDir, "manifest.json"), JSON.stringify({ ...original, version, tiles_sha256: checksum }));
    await page.goto("/");
    await expect.poll(() => responses.some((response) => response.url.includes(original.version))).toBe(true);

    responses.length = 0;
    await page.reload();
    await expect.poll(() => responses.some((response) =>
      response.url.includes(original.version) && response.cached,
    )).toBe(true);

    await symlink(`versions/${version}`, nextLink);
    await rename(nextLink, current);
    responses.length = 0;
    const freshArchive = page.waitForResponse((response) =>
      response.url().includes(`/tiles/versions/${version}/map.pmtiles?sha256=${checksum}`),
    );
    await page.reload();
    await expect.poll(() => responses.some((response) =>
      response.url.includes(version) && !response.cached,
    )).toBe(true);
    const fresh = await freshArchive;
    const range = /^bytes (\d+)-(\d+)\/(\d+)$/.exec(fresh.headers()["content-range"]);
    expect(range).not.toBeNull();
    expect(Number(range![3])).toBe(archive.length);
    expect(await fresh.body()).toEqual(archive.subarray(Number(range![1]), Number(range![2]) + 1));
  } finally {
    await rm(nextLink, { force: true });
    await symlink(originalTarget, nextLink);
    await rename(nextLink, current);
    await rm(versionDir, { recursive: true, force: true });
    await session.detach();
  }
});

test("reports no connection returned by routing", async ({ page }) => {
  await page.route("**/otp/gtfs/v1", (route) => route.fulfill({
    json: { data: { planConnection: { edges: [] } } },
  }));
  await page.goto("/");
  await openRoutePanel(page);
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
  await openRoutePanel(page);
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21");
  await page.locator("#to-lat").fill("52.23");
  await page.locator("#to-lon").fill("21.01");
  await page.getByRole("button", { name: "Wyznacz trasę" }).click();
  await expect(page.getByRole("status")).toContainText("pokazuję trasę pieszą");
});

test("ranks returned transit routes by arrival time and generalized cost", async ({ page }) => {
  await page.route("**/otp/gtfs/v1", (route) => route.fulfill({ json: {
    data: { planConnection: { edges: [
      { node: { start: "2026-12-15T06:20:00Z", end: "2026-12-15T06:40:00Z", generalizedCost: 1000,
        legs: [{ mode: "BUS", from: { name: "A" }, to: { name: "B" }, route: { shortName: "later" } }] } },
      { node: { start: "2026-12-15T06:00:00Z", end: "2026-12-15T06:10:00Z", generalizedCost: 1500,
        legs: [{ mode: "BUS", from: { name: "A" }, to: { name: "B" }, route: { shortName: "earlier" } }] } },
    ] } },
  } }));
  await page.goto("/");
  await openRoutePanel(page);
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21");
  await page.locator("#to-lat").fill("52.23");
  await page.locator("#to-lon").fill("21.01");
  await page.locator("#mode").selectOption("transit");
  await expect(page.locator("#arrival")).toHaveValue("07:50");
  await page.getByRole("button", { name: "Wyznacz trasę" }).click();
  await expect(page.locator("#legs")).toContainText("later");
});

test("finds separate rail and city bus services in the fixture graph", async ({ page }) => {
  await page.goto("/");
  await openRoutePanel(page);
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21");
  await page.locator("#to-lat").fill("52.23");
  await page.locator("#to-lon").fill("21.01");
  await page.locator("#mode").selectOption("transit");
  for (const [arrival, route] of [["08:05", "RAIL"], ["09:05", "BUS"]]) {
    await page.locator("#arrival").fill(arrival);
    await page.getByRole("button", { name: "Wyznacz trasę" }).click();
    await expect(page.locator("#legs")).toContainText(route);
  }
});

test("reports an unavailable routing service", async ({ page }) => {
  await page.route("**/otp/gtfs/v1", (route) => route.fulfill({ status: 503 }));
  await page.goto("/");
  await openRoutePanel(page);
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21");
  await page.locator("#to-lat").fill("52.23");
  await page.locator("#to-lon").fill("21.01");
  await page.getByRole("button", { name: "Wyznacz trasę" }).click();
  await expect(page.getByRole("status")).toContainText("niedostępny");
});

const photon = (features: unknown[]) => ({ type: "FeatureCollection", features });
const place = (name: string, lon: number, lat: number) => ({
  type: "Feature", geometry: { type: "Point", coordinates: [lon, lat] }, properties: { name, city: "Warszawa" },
});

test("address search sets point A from a chosen mocked result", async ({ page }) => {
  const queries: string[] = [];
  await page.route("**/geocode/**", (route) => {
    queries.push(new URL(route.request().url()).searchParams.get("q") ?? "");
    return route.fulfill({ json: photon([
      place("<img src=x onerror=window.pwned=1>", 21.0, 52.2),
      place("Drugi wynik", 21.1, 52.3),
    ]) });
  });
  await page.goto("/");
  await expect(page.getByText("wysyłany do lokalnego geokodera")).toBeVisible();
  await page.locator("#from-query").fill("Prosta 1");
  await expect(page.locator("#from-results button")).toHaveCount(2);
  expect(queries).toEqual(["Prosta 1"]);
  await expect(page.locator("#from-status")).toContainText("2 wyników");
  expect(await page.evaluate(() => (window as unknown as { pwned?: number }).pwned)).toBeUndefined();
  await expect(page.locator("#from-results img")).toHaveCount(0);
  await page.locator("#from-results button").nth(1).click();
  await expect(page.locator("#from-lat")).toHaveValue("52.300000");
  await expect(page.locator("#from-lon")).toHaveValue("21.100000");
  await expect(page.locator("#from-status")).toContainText("Drugi wynik");
  await openRoutePanel(page);
  await page.locator("#from-lat").fill("52.23");
  await expect(page.locator("#from-lat")).toHaveValue("52.23");
});

test("address search reports empty, error and unavailable results", async ({ page }) => {
  let reply: { status: number; json?: unknown } = { status: 200, json: photon([]) };
  await page.route("**/geocode/**", (route) => route.fulfill(reply));
  await page.goto("/");
  const query = page.locator("#from-query");
  await query.fill("nic");
  await expect(page.locator("#from-status")).toContainText("Nie znaleziono");
  reply = { status: 400 };
  await query.fill("zły");
  await expect(page.locator("#from-status")).toContainText("Nie udało się");
  reply = { status: 502 };
  await query.fill("brak usługi");
  await expect(page.locator("#from-status")).toContainText("niedostępne");
  await expect(page.locator("#from-results button")).toHaveCount(0);
});

test("point B accepts a named place and keeps point A", async ({ page }) => {
  const queries: string[] = [];
  await page.route("**/geocode/**", (route) => {
    queries.push(new URL(route.request().url()).searchParams.get("q") ?? "");
    return route.fulfill({ json: photon([place("I Liceum", 20.9, 52.1)]) });
  });
  await page.goto("/");
  await openRoutePanel(page);
  await page.locator("#from-lat").fill("52.2");
  await page.locator("#from-lon").fill("21.0");
  await page.locator("#to-query").fill("I Liceum");
  await expect(page.locator("#to-results button")).toHaveCount(1);
  expect(queries).toEqual(["I Liceum"]);
  await expect(page.locator("#to-status")).toContainText("punkt B");
  await page.locator("#to-results button").click();
  await expect(page.locator("#to-lat")).toHaveValue("52.100000");
  await expect(page.locator("#to-lon")).toHaveValue("20.900000");
  await expect(page.locator("#from-lat")).toHaveValue("52.2");
  await expect(page.locator("#to-status")).toContainText("I Liceum");
  await expect(page.getByRole("status")).toContainText("Wyznacz trasę");
});
