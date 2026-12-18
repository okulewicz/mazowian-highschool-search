import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
test.beforeEach(async ({ page }) => {
  await page.route("**/sources/manifest.json", (route) => route.fulfill({ json: { snapshot_id: "fixture", sources: [
    { kind: "static-gtfs", id: "warsaw", service_valid_from: "2026-12-14", service_valid_to: "2027-01-11" },
    { kind: "static-gtfs", id: "fixture-wkd", attribution: "Fixture Author", service_valid_to: "2027-01-11" },
    { kind: "static-gtfs", id: "fixture-city", attribution: "Fixture Author", service_valid_to: "2027-01-11" },
  ] } }));
  await page.route("**/routing/graph-manifest.json", (route) => route.fulfill({ json: {
    graph_sha256: "a".repeat(64), transport_snapshot_id: "fixture",
  } }));
  await page.route("**/data/classes.json", async (route) => route.fulfill({ body: await readFile(new URL("./fixtures/classes.synthetic.json", import.meta.url), "utf8") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ body: await readFile(new URL("./fixtures/schools.synthetic.json", import.meta.url), "utf8") }));
  await page.route("**/otp/gtfs/v1", (route) => route.fulfill({ status: 503 }));
});

test("map selects the origin and sources show current transport information", async ({ page }) => {
  const tiles = page.waitForResponse(
    (response) => /\/tiles\/(?:versions\/[0-9a-f]{64}\/)?map\.pmtiles$/.test(new URL(response.url()).pathname) && response.status() === 206,
  );
  await page.goto("/");
  const fundingLink = page.getByRole("link", { name: /Postaw mi kawę/ });
  await expect(fundingLink).toHaveAttribute("href", "https://buycoffee.to/okulewicz");
  await expect(fundingLink).toHaveAttribute("target", "_blank");
  await expect(fundingLink).toHaveAttribute("rel", "noopener noreferrer");
  const legend = page.locator('[aria-label="Legenda mapy"]');
  await expect(legend).toContainText("liceum");
  await expect(legend).toContainText("technikum");
  await expect(legend).toContainText("szkoła branżowa");
  await expect(legend).toContainText("typ nieznany");
  for (const type of ["liceum", "technikum", "branzowa", "unknown"]) {
    await expect(legend.locator(`[data-school-symbol="${type}"]`)).toHaveCSS("background-image", /^url\("data:image\/png;base64,/);
  }
  await expect(legend).toContainText("przystanek (OSM)");
  await expect(legend).not.toContainText("szkoła (OSM)");
  await expect(page.locator(".swatch.school")).toHaveCount(0);
  await tiles;
  const map = page.locator("#map canvas");
  await expect(map).toBeVisible();
  await map.click({ position: { x: 100, y: 100 } });
  await expect(page.locator("#from-query")).not.toHaveValue("");
  await expect(page.locator("#route-panel")).toHaveCount(0);
  await page.getByText("Źródła i atrybucje danych").click();
  await expect(page.getByText("Współrzędne są wysyłane", { exact: false })).toBeVisible();
  await expect(page.locator("#schedule-validity")).toContainText("fixture-wkd");
  await expect(page.locator("#schedule-validity")).toContainText("fixture-city");
  await expect(page.locator("#sources")).toContainText("fixture");
  await expect(page.locator("#sources")).toContainText("Fixture Author");
});

test("school popup close button does not cover its title", async ({ page }) => {
  const schools = JSON.parse(await readFile(new URL("./fixtures/schools.synthetic.json", import.meta.url), "utf8"));
  const classes = JSON.parse(await readFile(new URL("./fixtures/classes.synthetic.json", import.meta.url), "utf8"));
  schools.records = schools.records.slice(0, 1);
  classes.records = classes.records.filter((row: { school_id: string }) => row.school_id === schools.records[0].school_id);
  await page.route("**/data/schools.json", (route) => route.fulfill({ json: schools }));
  await page.route("**/data/classes.json", (route) => route.fulfill({ json: classes }));
  await page.goto("/");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 1 z 1");
  await page.waitForTimeout(2000);
  await page.locator("#map canvas").click();
  const popup = page.locator(".maplibregl-popup");
  await expect(popup).toBeVisible();
  const title = await popup.locator("strong").boundingBox();
  const close = await popup.getByRole("button", { name: "Close popup" }).boundingBox();
  expect(title).not.toBeNull();
  expect(close).not.toBeNull();
  expect(close!.x).toBeGreaterThanOrEqual(title!.x + title!.width);
  await popup.getByRole("button", { name: "Close popup" }).click();
  await expect(popup).toHaveCount(0);
});

test("schools at the same full address share a mixed icon and remain individually selectable", async ({ page }) => {
  const schools = JSON.parse(await readFile(new URL("./fixtures/schools.synthetic.json", import.meta.url), "utf8"));
  const classes = JSON.parse(await readFile(new URL("./fixtures/classes.synthetic.json", import.meta.url), "utf8"));
  for (const [index, school] of schools.records.entries()) {
    Object.assign(school, { city: "Warszawa", street: "Testowa", number: "1",
      lat: index === 1 ? null : 52.24, lon: index === 1 ? null : 20.98 });
  }
  const ids = new Set(schools.records.map((school: { school_id: string }) => school.school_id));
  classes.records = classes.records.filter((row: { school_id: string }) => ids.has(row.school_id));
  await page.route("**/data/schools.json", (route) => route.fulfill({ json: schools }));
  await page.route("**/data/classes.json", (route) => route.fulfill({ json: classes }));
  await page.goto("/");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 3 z 3");
  const legend = page.locator('[aria-label="Legenda mapy"]');
  await expect(legend.locator(".school-symbol")).toHaveCount(4);
  await page.waitForTimeout(2000);
  await page.locator("#map canvas").click();
  const popup = page.locator(".maplibregl-popup");
  await expect(popup).toContainText("Liceum Testowe nr 1");
  await expect(popup).not.toContainText("Wspólny adres");
  await expect(popup.locator("p")).toHaveCount(0);
  const showClasses = popup.getByRole("button", { name: "Pokaż klasy" });
  await expect(showClasses).toHaveCount(schools.records.length);
  for (const school of schools.records) {
    const entry = popup.locator(".map-popup-school").filter({ hasText: school.name });
    await entry.getByRole("button", { name: "Pokaż klasy" }).click();
    await expect(page.locator(`#schools-list [data-id="${school.school_id}"] summary`)).toBeFocused();
  }
  await page.getByRole("button", { name: "Powiększ mapę" }).click();
  await expect(popup).toContainText("Wspólny adres");
  await expect(popup).toContainText("progi");
  await expect(popup.getByRole("button", { name: "Pokaż w tabeli" })).toHaveCount(3);
  schools.records = schools.records.filter((school: { school_type: string }) => school.school_type !== "LO");
  classes.records = classes.records.filter((row: { school_id: string }) => row.school_id !== "wola-liceum-testowe-1");
  await page.reload();
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 2 z 2");
  await expect(legend.locator(".school-symbol")).toHaveCount(4);
  await page.waitForTimeout(2000);
  await page.locator("#map canvas").click();
  await expect(popup.getByRole("button", { name: "Pokaż klasy" })).toHaveCount(2);
  await page.locator("#f-name").fill("Branżowa Szkoła I Stopnia Testowa nr 3");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 1 z 2");
  await expect(popup).toHaveCount(0);
});

test("renders the basemap from versioned raster tiles with a persistent server cache", async ({ page, request }) => {
  const requests: string[] = [];
  page.on("request", (req) => requests.push(req.url()));
  const tile = page.waitForResponse((response) => /\/tiles\/raster\/[0-9a-f]{64}\/\d+\/\d+\/\d+\.png$/.test(new URL(response.url()).pathname) && response.status() === 200);
  const manifest = page.waitForResponse((response) => new URL(response.url()).pathname === "/tiles/manifest.json");
  const script = page.waitForResponse((response) => /\/assets\/.*\.js$/.test(new URL(response.url()).pathname));
  const html = await page.goto("/");
  expect(html?.headers()["cache-control"]).toContain("no-store");
  expect((await manifest).headers()["cache-control"]).toContain("no-store");
  const scriptHeaders = (await script).headers();
  expect(scriptHeaders["cache-control"]).toContain("immutable");
  expect(scriptHeaders["content-encoding"]).toBe("gzip");
  const response = await tile;
  expect(response.headers()["content-type"]).toBe("image/png");
  expect(response.headers()["cache-control"]).toContain("immutable");
  // A second request for the same tile is served from the shared nginx cache, not rendered again.
  const again = await request.get(response.url());
  expect(again.headers()["x-tile-cache"]).toBe("HIT");
  // Labels are drawn in the browser from the versioned PMTiles archive.
  await expect.poll(() => requests.some((url) => /\/tiles\/versions\/[0-9a-f]{64}\/map\.pmtiles$/.test(url))).toBe(true);
  await expect(page.locator("#map-status")).toBeEmpty();
});

test("an unknown tile version is not rendered", async ({ request }) => {
  const response = await request.get(`/tiles/raster/${"0".repeat(64)}/5/17/10.png`);
  expect(response.status()).toBe(404);
});

test("shows the app version in the footer", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("#app-version")).not.toBeEmpty();
});

test("warns that the basemap is unavailable if the manifest is invalid", async ({ page }) => {
  await page.route("**/tiles/manifest.json", (route) => route.fulfill({ json: { version: "wrong" } }));
  const rasterRequests: string[] = [];
  page.on("request", (req) => { if (req.url().includes("/tiles/raster/")) rasterRequests.push(req.url()); });
  await page.goto("/");
  await expect(page.locator("#map-status")).toContainText("Nie można sprawdzić wersji mapy");
  expect(rasterRequests).toEqual([]);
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
  await expect(page.locator("#sources-panel")).not.toHaveAttribute("open", "");
  await page.locator("#from-query").fill("Prosta 1");
  await expect(page.locator("#from-results button")).toHaveCount(2);
  expect(queries).toEqual(["Prosta 1"]);
  await expect(page.locator("#from-status")).toContainText("2 wyników");
  expect(await page.evaluate(() => (window as unknown as { pwned?: number }).pwned)).toBeUndefined();
  await expect(page.locator("#from-results img")).toHaveCount(0);
  await page.locator("#from-results button").nth(1).click();
  await expect(page.locator("#from-query")).toHaveValue("Drugi wynik, Warszawa");
  await expect(page.locator("#from-status")).toBeEmpty();
  await page.reload();
  await expect(page.locator("#from-query")).toHaveValue("Drugi wynik, Warszawa");
  await page.locator("#clear-origin").click();
  await page.reload();
  await expect(page.locator("#from-query")).toHaveValue("");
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
