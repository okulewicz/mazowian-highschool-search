import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import type { Page } from "@playwright/test";

const fixture = (name: string) => readFile(new URL(`./fixtures/${name}.synthetic.json`, import.meta.url), "utf8");

async function setOrigin(page: Page, latitude: number, longitude: number) {
  await page.route("**/geocode/**", (route) => route.fulfill({ json: { type: "FeatureCollection", features: [{
    type: "Feature", geometry: { type: "Point", coordinates: [longitude, latitude] }, properties: { name: "Adres testowy" },
  }] } }));
  await page.locator("#from-query").fill(`Adres ${latitude}`);
  await page.getByRole("button", { name: "Szukaj", exact: true }).click();
  await page.locator("#from-results button").first().click();
}

test.beforeEach(async ({ page }) => {
  await page.route("**/sources/manifest.json", (route) => route.fulfill({ json: { snapshot_id: "fixture", sources: [
    { kind: "static-gtfs", id: "warsaw", service_valid_from: "2026-12-14", service_valid_to: "2027-01-11" },
  ] } }));
  await page.route("**/routing/graph-manifest.json", (route) => route.fulfill({ json: {
    graph_sha256: "a".repeat(64), transport_snapshot_id: "fixture",
  } }));
});

test("collapsed filters fit common desktop viewports without wrapping their labels", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.route("**/data/manifest.json", (route) => route.fulfill({ json: { version: "v1", demo: true, source_details: [] } }));
  await page.goto("/");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 4 z 4");
  await expect(page.locator("#data-label")).toContainText("Dane demonstracyjne");
  await expect(page.locator("#f-sort")).toHaveValue("travel");
  for (const width of [1024, 1366, 1920]) {
    await page.setViewportSize({ width, height: 768 });
    const layout = await page.locator(".filters").evaluate((panel) => {
      const wrapped = [...panel.querySelectorAll("label")].flatMap((label) => {
        if (!(label as HTMLElement).offsetParent) return [];
        return [...label.childNodes].filter((node) => node.nodeType === Node.TEXT_NODE && node.textContent?.trim())
          .filter((node) => {
            const range = document.createRange();
            range.selectNodeContents(node);
            return range.getClientRects().length > 1;
          }).map((node) => node.textContent?.trim());
      });
      return { overflow: panel.scrollHeight - panel.clientHeight, wrapped };
    });
    expect(layout, `viewport width ${width}`).toEqual({ overflow: 0, wrapped: [] });
    const page_ = await page.evaluate(() => ({ scroll: document.documentElement.scrollHeight, client: document.documentElement.clientHeight }));
    expect(page_.scroll, `no outer page scrollbar at ${width}`).toBeLessThanOrEqual(page_.client);
    const rowLayout = await page.locator(".school-row").first().evaluate((row) => ({
      contentWidth: row.scrollWidth,
      backgroundWidth: row.clientWidth,
      background: getComputedStyle(row).backgroundColor,
    }));
    expect(rowLayout.background).toBe("rgb(255, 255, 255)");
    expect(rowLayout.contentWidth).toBeLessThanOrEqual(rowLayout.backgroundWidth);
  }
});

test("comparison tray list uses surrounding vertical scrolling at every viewport size", async ({ page }) => {
  const classes = JSON.parse(await fixture("classes"));
  const template = classes.records.find((row: { class_id: string }) => row.class_id === "c-1a-2026");
  classes.records.push(...Array.from({ length: 6 }, (_, index) => ({
    ...template,
    class_id: `tray-overflow-${index}`,
    class_label_raw: `Profil dodatkowy ${index + 1}`,
    class_code: `T${index + 1}`,
  })));
  await page.route("**/data/classes.json", (route) => route.fulfill({ json: classes }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");

  await expect(page.locator("#schools-status")).toContainText("Szkoły:");
  const options = page.getByLabel(/^Porównaj:/);
  const optionCount = await options.count();
  expect(optionCount).toBeGreaterThan(8);
  for (let index = 0; index < optionCount; index++) await options.nth(index).check();

  const list = page.locator("#tray-list");
  await expect(list.locator("li")).toHaveCount(optionCount);
  for (const viewport of [{ width: 390, height: 844 }, { width: 1366, height: 768 }]) {
    await page.setViewportSize(viewport);
    const metrics = await list.evaluate((element) => ({
      height: element.getBoundingClientRect().height,
      scrollHeight: element.scrollHeight,
      clientHeight: element.clientHeight,
      maxHeight: getComputedStyle(element).maxHeight,
      overflowY: getComputedStyle(element).overflowY,
    }));
    expect(metrics.height).toBeGreaterThan(256);
    expect(metrics.scrollHeight).toBe(metrics.clientHeight);
    expect(metrics.maxHeight).toBe("none");
    expect(metrics.overflowY).toBe("visible");
  }
});

test("map fits the active list or comparison together with the origin", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.route("**/otp/gtfs/v1", (route) => route.fulfill({ status: 503 }));
  await page.goto("/");
  await page.getByLabel(/^Porównaj: 1A - \(O\) - mat/).check();
  await setOrigin(page, 52.15, 21.05);
  await page.locator("#f-name").fill("Branżowa");
  const markerWithinMap = () => page.locator(".marker.compared").first().evaluate((marker) => {
    const point = marker.getBoundingClientRect();
    const map = document.querySelector("#map")!.getBoundingClientRect();
    return point.left >= map.left && point.right <= map.right && point.top >= map.top && point.bottom <= map.bottom;
  });
  await expect.poll(markerWithinMap).toBe(false);
  await page.locator("#tab-compare").click();
  await expect.poll(markerWithinMap).toBe(true);
  await page.locator("#tab-list").click();
  await expect.poll(markerWithinMap).toBe(false);
});

test("comparison follows the selected school sort and removes the intended entry", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.goto("/");
  await page.getByLabel("Porównaj: 1A - (O) - mat, geo, ang (ang - niem)", { exact: true }).check();
  await page.getByLabel("Porównaj: 1A - (O) - pol, hist", { exact: true }).check();
  await page.locator("#f-sort").selectOption("threshold-asc");
  await page.locator("#tab-compare").click();
  const headers = page.locator("#compare-head th");
  await expect(headers.nth(1)).toContainText("unknown-school-9");
  await expect(headers.nth(2)).toContainText("Liceum Testowe nr 1");
  await page.locator("#f-sort").selectOption("threshold-desc");
  await expect(headers.nth(1)).toContainText("Liceum Testowe nr 1");
  await expect(headers.nth(2)).toContainText("unknown-school-9");
  await headers.nth(1).getByRole("button", { name: /Usuń z porównania/ }).click();
  await expect(headers).toHaveCount(2);
  await expect(headers.nth(1)).toContainText("unknown-school-9");
});

test("sort options show direction arrows and compared classes follow their own threshold", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.goto("/");
  await expect(page.locator("#f-sort option")).toHaveText(["nazwa ↑", "najwyższy próg ↓", "najniższy próg ↑", "czas komunikacją ↑"]);
  await page.getByLabel("Porównaj: 1A - (O) - mat, geo, ang (ang - niem)", { exact: true }).check();
  await page.getByLabel("Porównaj: 1B - (D) - biol, chem, ang (ang - hiszp)", { exact: true }).check();
  await page.getByLabel("Porównaj: 1A - (O) - pol, hist", { exact: true }).check();
  await page.locator("#tab-compare").click();
  const headers = page.locator("#compare-head th");
  await page.locator("#f-sort").selectOption("threshold-asc");
  await expect(headers.nth(1)).toContainText("pol, hist");
  await expect(headers.nth(2)).toContainText("mat, geo");
  await expect(headers.nth(3)).toContainText("biol, chem");
  await page.locator("#f-sort").selectOption("threshold-desc");
  await expect(headers.nth(1)).toContainText("mat, geo");
  await expect(headers.nth(2)).toContainText("pol, hist");
  await expect(headers.nth(3)).toContainText("biol, chem");
});
test("lists classes, labels thresholds and filters; travel time comes from the routing API", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  let routingBodies = 0;
  const queries: string[] = [];
  await page.route("**/otp/gtfs/v1", async (route) => {
    routingBodies++;
    const body = route.request().postData() ?? "";
    queries.push(body);
    const bike = body.includes("direct: [BICYCLE]");
    const start = bike ? "2026-12-15T06:32:00Z" : "2026-12-15T06:10:00Z";
    const end = "2026-12-15T06:50:00Z";
    await route.fulfill({ contentType: "application/json", body: JSON.stringify({ data: { planConnection: { edges: [
      { node: { start, end, generalizedCost: 1000, legs: [{ mode: bike ? "BICYCLE" : "BUS", from: { name: "A" }, to: { name: "B" }, route: bike ? null : { shortName: "1" }, legGeometry: null }] } },
    ] } } }) });
  });
  await page.goto("/");
  const list = page.locator("#schools-list");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 4 z 4");
  await expect(list).toContainText("Liceum Testowe nr 1");
  await expect(list).toContainText("150,5 · 171,25 · 190");
  await expect(list.locator('[title^="Próg zakwalifikowanych 2026: min 150,5, mediana 171,25, max 190"]')).toHaveCount(1);
  await expect(list).toContainText("Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych progów. Znasz je? Zgłoś w issue");
  const report = list.getByRole("link", { name: "Zgłoś w issue" }).first();
  await expect(report).toHaveAttribute("href", "https://github.com/okulewicz/mazowian-highschool-search/issues/121");
  await expect(report).toHaveAttribute("target", "_blank");
  await expect(report).toHaveAttribute("rel", /noopener/);
  await expect(list).toContainText("Identyfikator wstępny");
  await expect(list.locator("a[href^='javascript']")).toHaveCount(0);

  await page.locator("#f-type").selectOption("technikum");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 1 z 4");
  await expect(list).toContainText("Technik programista");
  await page.locator("#f-type").selectOption("");
  await page.locator("#more-filters summary").click();
  await page.locator("#f-bilingual").check();
  await expect(list).toContainText("1B - (D)");
  await expect(list).not.toContainText("1A - (O)");
  await expect(list).not.toContainText("Technik programista");
  await page.locator("#f-bilingual").uncheck();

  await expect(page.locator("#arrival")).toHaveValue("07:50");
  await expect(page.locator("#arrival-date-note")).toContainText("2026-12-15");
  await setOrigin(page, 52.23, 21);
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem dla 2 szkół");
  await expect(page.locator("#travel-progress")).toHaveJSProperty("value", 4);
  await expect(list.locator(".col-travel").first()).toContainText("Komunikacja: 40 min");
  await expect(list.locator(".col-travel").first()).toContainText("Rower: 18 min");
  const commuteLines = list.locator(".col-travel").first().locator(".commute-line");
  await expect(commuteLines).toHaveCount(2);
  await expect(commuteLines.first()).toHaveCSS("display", "block");
  await expect(list).not.toContainText(/szacunek OTP|Dojazd:/);
  expect(routingBodies).toBe(4);
  expect(queries.every((body) => JSON.parse(body).query.includes('latestArrival: "2026-12-15T06:50:00.000Z"'))).toBe(true);
  await page.locator("#f-travel").fill("30");
  await expect(list).not.toContainText("Liceum Testowe nr 1");
  await expect(list).toContainText("Technikum Testowe nr 2");
  await setOrigin(page, 52.24, 21);
  await expect.poll(() => routingBodies).toBe(8);
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem");
});

test("shows the latest historical threshold as a school-level fallback with its uncertainty and source", async ({ page }) => {
  const classes = JSON.parse(await fixture("classes"));
  const schools = JSON.parse(await fixture("schools"));
  schools.records.push({
    school_id: "piaseczno-lo", name: "Liceum Piaseczyńskie", school_type: "LO",
    city: "Piaseczno", district: null, street: "ul. Testowa", number: "1", flags: [],
  });
  classes.records.push({
    class_id: "piaseczno-current", school_id: "piaseczno-lo", school_year: "2026/2027",
    id_status: "confirmed", class_label_raw: "Klasa A", min_points: null, max_points: null, median_points: null,
  }, {
    class_id: "piaseczno-archive", school_id: "piaseczno-lo", school_year: "2024/2025",
    id_status: "confirmed", class_label_raw: "Profil X", min_points: 120, max_points: 150, median_points: null,
    points_year: 2024, points_kind: "zakwalifikowani", points_scale: null,
    source: "piaseczno-thresholds-county", source_kind: "official_public", source_url: "https://example.org/archive",
  });
  await page.route("**/data/classes.json", (route) => route.fulfill({ json: classes }));
  await page.route("**/data/schools.json", (route) => route.fulfill({ json: schools }));
  await page.goto("/");
  await page.locator("#f-points").fill("100");
  await expect(page.locator("#points-filter-warning")).toContainText("błędnie wykluczyć szkołę");
  await expect(page.locator('.school-row[data-id="piaseczno-lo"]')).toHaveCount(0);
  await page.locator("#f-points").fill("120");
  const row = page.locator('.school-row[data-id="piaseczno-lo"]');
  await expect(row.locator("summary .col-points")).toContainText("120 pkt · 2024/2025 (orientacyjnie; skala nieznana)");
  await expect(row).toContainText("najnowszego archiwum (2024/2025; zakwalifikowanych)");
  await expect(row).toContainText("Nieznaną skalę porównuję orientacyjnie bez przeliczania; wynik może być błędny");
  await expect(row.locator("table.classes").first()).toContainText("brak oficjalnego progu");
  await expect(row.locator("table.classes").first()).not.toContainText("120");
  const archive = row.locator(".historical-thresholds");
  await expect(archive).toContainText("Próg zakwalifikowanych 2024/2025: min 120, max 150");
  await expect(archive).toContainText("skala nieznana; ewentualny filtr orientacyjny bez przeliczania");
  await expect(archive.getByRole("link", { name: "źródło" })).toHaveAttribute("href", "https://example.org/archive");
});

test("comparison displays languages on separate lines and computes both commute modes once per school", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  const modes: string[] = [];
  let pending = 0;
  let maxPending = 0;
  await page.route("**/otp/gtfs/v1", async (route) => {
    const bike = route.request().postData()?.includes("direct: [BICYCLE]");
    modes.push(bike ? "bike" : "transit");
    maxPending = Math.max(maxPending, ++pending);
    await new Promise((resolve) => setTimeout(resolve, 50));
    const start = bike ? "2026-12-15T06:32:00Z" : "2026-12-15T06:16:00Z";
    const end = "2026-12-15T06:50:00Z";
    await route.fulfill({ json: { data: { planConnection: { edges: [{ node: {
      start, end, generalizedCost: 1000, legs: [
        { mode: bike ? "BICYCLE" : "BUS", from: { name: "A" }, to: { name: "B" }, route: bike ? null : { shortName: "1" } },
      ],
    } }] } } } });
    pending--;
  });
  await page.goto("/");
  await page.getByLabel(/^Porównaj: 1A - \(O\) - mat/).check();
  await page.getByLabel(/^Porównaj: 1B - \(D\)/).check();
  await page.locator("#compare-open").click();
  const table = page.locator("#compare-table");
  const cells = (label: string) => table.getByRole("row", { name: new RegExp(`^${label} `) }).getByRole("cell");
  const sourceCells = cells("Źródło danych");
  await expect(sourceCells.first().getByRole("link", { name: "źródło" })).toHaveAttribute("href", "https://example.invalid/plan");
  await expect(sourceCells.nth(1)).toContainText("synthetic-fixture");
  await expect(sourceCells.nth(1).getByRole("link")).toHaveCount(0);
  await expect(cells("Język").first()).toHaveCSS("white-space", "pre-line");
  expect(await cells("Język").allTextContents()).toEqual([
    "angielski\nniemiecki", "angielski\nhiszpański (wiodący w klasie dwujęzycznej)",
  ]);
  await expect(cells("Dojazd komunikacją")).toHaveText(["nie obliczono", "nie obliczono"]);
  await expect(cells("Dojazd rowerem")).toHaveText(["nie obliczono", "nie obliczono"]);
  await setOrigin(page, 52.23, 21);
  await expect(cells("Dojazd komunikacją")).toHaveText(["34 min", "34 min"]);
  await expect(cells("Dojazd rowerem")).toHaveText(["18 min", "18 min"]);
  await expect(cells("Dojazd komunikacją").first()).toHaveAttribute("title", "34 min (bez przesiadek)");
  await expect(cells("Dojazd komunikacją").first()).toHaveCSS("text-overflow", "ellipsis");
  await expect(cells("Dojazd komunikacją").first()).toHaveCSS("white-space", "nowrap");
  await page.locator("#compare-travel").click();
  await expect(cells("Dojazd komunikacją")).toHaveText(["34 min", "34 min"]);
  await expect(cells("Dojazd rowerem")).toHaveText(["18 min", "18 min"]);
  await expect(page.locator("#tray-status")).toContainText("czasy są w tabeli porównania");
  await expect(page.locator("#tray-status")).not.toContainText("34 min");
  await expect(page.locator("#tray-list li").first()).toContainText("18 min");
  await expect(table.getByRole("rowheader", { name: "Dojazd", exact: true })).toHaveCount(0);
  await expect(table).not.toContainText("OTP");
  await page.locator("#compare-travel").click();
  expect(modes.filter((mode) => mode === "transit")).toHaveLength(2);
  expect(modes.filter((mode) => mode === "bike")).toHaveLength(2);
  expect(maxPending).toBeGreaterThan(1);
  expect(maxPending).toBeLessThanOrEqual(10);
  await page.locator("#arrival").fill("08:00");
  await expect.poll(() => modes.length).toBe(8);
  await expect(cells("Dojazd komunikacją")).toHaveText(["34 min", "34 min"]);
  await expect(cells("Dojazd rowerem")).toHaveText(["18 min", "18 min"]);
  await expect(page.locator("#tray-status")).toBeEmpty();
});

test("limits concurrent route requests to ten and completes the queue", async ({ page }) => {
  const schoolData = JSON.parse(await fixture("schools"));
  const classData = JSON.parse(await fixture("classes"));
  const school = schoolData.records[0], item = classData.records[0];
  schoolData.records = Array.from({ length: 8 }, (_, index) => ({
    ...school, school_id: `fixture-school-${index}`, name: `Szkoła testowa ${index}`,
  }));
  classData.records = schoolData.records.map((record: { school_id: string }, index: number) => ({
    ...item, school_id: record.school_id, class_id: `fixture-class-${index}`,
  }));
  await page.route("**/data/classes.json", (route) => route.fulfill({ json: classData }));
  await page.route("**/data/schools.json", (route) => route.fulfill({ json: schoolData }));
  let pending = 0, peak = 0, total = 0;
  await page.route("**/otp/gtfs/v1", async (route) => {
    total++;
    peak = Math.max(peak, ++pending);
    await new Promise((resolve) => setTimeout(resolve, 100));
    await route.fulfill({ status: 503 });
    pending--;
  });
  await page.goto("/");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 8 z 8");
  await setOrigin(page, 52.23, 21);
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem dla 8 szkół.");
  expect(total).toBe(16);
  expect(peak).toBe(10);
  await expect(page.locator("#travel-progress")).toHaveJSProperty("value", 16);
});

test("retries rate-limited routes without caching the rejection", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  const attempts = new Map<string, number>();
  await page.route("**/otp/gtfs/v1", (route) => {
    const query = route.request().postData() ?? "";
    const count = (attempts.get(query) ?? 0) + 1;
    attempts.set(query, count);
    if (count === 1) return route.fulfill({ status: 429 });
    const bike = query.includes("direct: [BICYCLE]");
    return route.fulfill({ json: { data: { planConnection: { edges: [{ node: {
      start: "2026-12-15T06:20:00Z", end: "2026-12-15T06:50:00Z", generalizedCost: 1000,
      legs: [{ mode: bike ? "BICYCLE" : "BUS", from: { name: "A" }, to: { name: "B" }, route: bike ? null : { shortName: "1" } }],
    } }] } } } });
  });
  await page.goto("/");
  await setOrigin(page, 52.23, 21);
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem");
  await expect(page.locator("#travel-status")).not.toContainText("Nie udało");
  expect([...attempts.values()]).toEqual([2, 2, 2, 2]);
  await page.reload();
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem");
  expect([...attempts.values()]).toEqual([2, 2, 2, 2]);
});

test("restores successful routes by school and recalculates when route inputs or graph change", async ({ page }) => {
  const schools = JSON.parse(await fixture("schools"));
  await page.route("**/data/classes.json", async (route) => route.fulfill({ body: await fixture("classes") }));
  await page.route("**/data/schools.json", (route) => route.fulfill({ json: schools }));
  let graph = "a".repeat(64);
  await page.route("**/routing/graph-manifest.json", (route) => route.fulfill({ json: {
    graph_sha256: graph, transport_snapshot_id: "fixture",
  } }));
  const requests: string[] = [];
  await page.route("**/otp/gtfs/v1", (route) => {
    const body = route.request().postData() ?? "";
    requests.push(body);
    const bike = body.includes("direct: [BICYCLE]");
    return route.fulfill({ json: { data: { planConnection: { edges: [{ node: {
      start: "2026-12-15T06:20:00Z", end: "2026-12-15T06:50:00Z", generalizedCost: 1000,
      legs: [{ mode: bike ? "BICYCLE" : "BUS", from: { name: "A" }, to: { name: "B" },
        route: bike ? null : { shortName: "1" }, legGeometry: { points: "_p~iF~ps|U_ulLnnqC_mqNvxq`@" } }],
    } }] } } } });
  });
  await page.goto("/");
  await setOrigin(page, 52.23, 21);
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem");
  expect(requests).toHaveLength(4);
  const saved = await page.evaluate(async () => {
    const database = await new Promise<IDBDatabase>((resolve, reject) => {
      const request = indexedDB.open("mazowian-school-routes", 1);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    const values = await new Promise<{ coordinates: number[][] }[]>((resolve, reject) => {
      const request = database.transaction("routes").objectStore("routes").getAll();
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    database.close();
    return values;
  });
  expect(saved).toHaveLength(4);
  expect(saved.every((route) => route.coordinates.length >= 2)).toBe(true);
  await page.reload();
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem");
  await expect(page.locator("#from-query")).toHaveValue("Adres testowy");
  await expect(page.locator(".col-travel").first()).toContainText("Rower: 30 min");
  expect(requests).toHaveLength(4);
  await page.locator("#arrival").fill("08:00");
  await expect.poll(() => requests.length).toBe(8);
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem");
  graph = "b".repeat(64);
  await page.reload();
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem");
  expect(requests).toHaveLength(12);
  const school = schools.records.find((record: { lat: number | null }) => typeof record.lat === "number");
  expect(school).toBeDefined();
  school.lat += 0.001;
  await page.reload();
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem");
  expect(requests).toHaveLength(14);
  await setOrigin(page, 52.22, 21);
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem");
  expect(requests).toHaveLength(18);
  await setOrigin(page, 52.23, 21);
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem");
  expect(requests).toHaveLength(18);
  await page.locator("#clear-origin").click();
  await page.reload();
  await expect(page.locator("#from-query")).toHaveValue("");
  expect(requests).toHaveLength(18);
});

test("does not cache failed routes and retries them after reload", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ body: await fixture("schools") }));
  let requests = 0;
  await page.route("**/otp/gtfs/v1", (route) => {
    requests++;
    const bike = route.request().postData()?.includes("direct: [BICYCLE]");
    if (bike) return route.fulfill({ status: 503 });
    return route.fulfill({ json: { data: { planConnection: { edges: [{ node: {
      start: "2026-12-15T06:20:00Z", end: "2026-12-15T06:50:00Z", generalizedCost: 1000,
      legs: [{ mode: "BUS", from: { name: "A" }, to: { name: "B" }, route: { shortName: "1" } }],
    } }] } } } });
  });
  await page.goto("/");
  await setOrigin(page, 52.23, 21);
  await expect(page.locator("#travel-status")).toContainText("Nie udało się obliczyć 2 tras");
  expect(requests).toBe(4);
  await page.reload();
  await expect(page.locator("#travel-status")).toContainText("Nie udało się obliczyć 2 tras");
  expect(requests).toBe(6);
});

test("reports an unavailable route cache and still calculates both modes", async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(window, "indexedDB", { configurable: true, value: undefined }));
  await page.route("**/data/classes.json", async (route) => route.fulfill({ body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ body: await fixture("schools") }));
  let requests = 0;
  await page.route("**/otp/gtfs/v1", (route) => { requests++; return route.fulfill({ status: 503 }); });
  await page.goto("/");
  await setOrigin(page, 52.23, 21);
  await expect(page.locator("#route-cache-status")).toContainText("Nie można odczytać zapisanych tras");
  await expect(page.locator("#travel-status")).toContainText("Nie udało się obliczyć 4 tras");
  expect(requests).toBe(4);
});

test("says so when the classes artifact is not published", async ({ page }) => {
  await page.route("**/data/classes.json", (route) => route.fulfill({ status: 404, body: "" }));
  await page.goto("/");
  await expect(page.locator("#schools-status")).toContainText("Brak opublikowanych danych o klasach");
});

test("compares a selected Piaseczno archive with a newer Warsaw class", async ({ page }) => {
  const classes = JSON.parse(await fixture("classes"));
  const schoolId = "piaseczno-archive-school";
  const sourceUrl = "https://example.org/official?year=2025%2F2026";
  classes.records.push({
    school_id: schoolId, class_id: "archive-a", class_label_raw: "Dawny profil testowy",
    school_year: "2025/2026", id_status: "confirmed", min_points: 127.5, points_kind: "przyjeci", points_year: 2025,
    source: "piaseczno-thresholds-school-2025-2026", source_kind: "official_public", source_url: sourceUrl,
  });
  await page.route("**/data/classes.json", (route) => route.fulfill({ json: classes }));
  await page.route("**/data/schools.json", async (route) => {
    const schools = JSON.parse(await fixture("schools"));
    schools.records.push({
      school_id: schoolId, name: "Liceum Testowe w Piasecznie", city: "Piaseczno", school_type: "LO",
      street: null, lat: null, lon: null, geocode_status: "unknown", flags: [], source_year: "2026/2027",
    });
    await route.fulfill({ json: schools });
  });
  await page.goto("/");
  const archive = page.locator(".historical-thresholds").filter({ hasText: "Dawny profil testowy" });
  await expect(archive).toContainText("Próg przyjętych 2025/2026: min 127,5 (skala nieznana; ewentualny filtr orientacyjny bez przeliczania).");
  await expect(archive.getByRole("link", { name: "źródło" })).toHaveAttribute("href", sourceUrl);
  const checkbox = archive.getByRole("checkbox", { name: "Porównaj: Dawny profil testowy" });
  await checkbox.check();
  await expect(page.locator("#tray-list")).toContainText("Dawny profil testowy");
  await expect(page.getByText("Wybrane klasy zapisano lokalnie w tej przeglądarce.")).toBeVisible();
  await page.reload();
  await expect(checkbox).toBeChecked();
  await page.getByLabel("Porównaj: 1A - (O) - mat, geo, ang (ang - niem)", { exact: true }).check();
  await page.locator("#compare-open").click();
  const table = page.locator("#compare-table");
  await expect(table.getByRole("row", { name: /^Próg min/ })).toHaveText(/150,5.*127,5\*/);
  await expect(page.locator("#compare-warnings")).toContainText("Skala archiwalnych progów nie jest potwierdzona jako 200 punktów");
  await expect(page.locator("#compare-notes")).toContainText("2025/2026 jest starszy");
  await expect(page.locator("#compare-warnings")).toContainText("Progi pochodzą z różnych lat");
  await expect(table.getByRole("row", { name: /^Źródło danych/ }).locator(`a[href="${sourceUrl}"]`))
    .toHaveAttribute("href", sourceUrl);
});

test("explains the required local WTP configuration when the active manifest lacks WTP", async ({ page }) => {
  await page.route("**/sources/manifest.json", (route) => route.fulfill({ json: { sources: [
    { kind: "static-gtfs", id: "wkd", service_valid_from: "2026-01-01", service_valid_to: "2026-12-12" },
  ] } }));
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  let routingRequests = 0;
  await page.route("**/otp/gtfs/v1", (route) => {
    routingRequests++;
    return route.fulfill({ status: 500 });
  });
  await page.goto("/");
  await expect(page.locator("#arrival-date-note")).toContainText("docker-compose.wtp.yml");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 4 z 4");
  await setOrigin(page, 52.23, 21);
  await expect(page.locator("#travel-status")).toContainText("Nie można obliczyć dojazdu bez dostępnego dnia");
  expect(routingRequests).toBe(0);
});

test("filters by profile tags and subjects and compares classes side by side", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.goto("/");
  const list = page.locator("#schools-list");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 4 z 4");

  await page.locator("#direction-filters summary").click();
  await page.getByLabel("informatyczny", { exact: true }).check();
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 1 z 4");
  await expect(list).toContainText("Technik programista");
  await page.getByLabel("informatyczny", { exact: true }).uncheck();
  await page.locator("#more-filters summary").click();
  await page.getByLabel("fizyka (fiz)").check();
  await expect(list).toContainText("1C - (S) - mat, fiz, ang");
  await expect(list).not.toContainText("1A - (O) - mat, geo, ang");
  await page.getByLabel("fizyka (fiz)").uncheck();
  await page.locator("#f-class-type").selectOption("sportowy");
  await expect(list).toContainText("1C - (S)");
  await expect(list).not.toContainText("1B - (D)");
  await page.locator("#f-class-type").selectOption("");

  await page.getByLabel("Porównaj: 1A - (O) - mat, geo, ang (ang - niem)", { exact: true }).check();
  await page.getByLabel("Porównaj: Technik programista - mat (ang - niem)", { exact: true }).check();
  await expect(page.locator("#tray-list")).toContainText("Technik programista");
  await page.locator("#compare-open").click();
  const table = page.locator("#compare-table");
  await expect(page.locator("#compare-status")).toContainText("Porównanie: 2 pozycji");
  await expect(table.getByRole("row", { name: /^Próg min/ })).toContainText("150,5");
  await expect(table.getByRole("row", { name: /^Próg med/ })).toContainText("171,25");
  await expect(table.getByRole("row", { name: /^Próg max/ })).toContainText("190");
  await expect(table.getByRole("rowheader", { name: "Próg", exact: true })).toHaveCount(0);
  const notes = page.locator("#compare-notes");
  await expect(notes).toContainText("Rodzaj progu: zakwalifikowanych (kolumna 1).");
  await expect(notes).toContainText("Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych progów. Znasz je? Zgłoś w issue");
  await expect(notes.getByRole("link", { name: "Zgłoś w issue" })).toHaveAttribute("href", /issues\/121$/);
  await expect(table).toContainText("Źródło: synthetic-fixture (dane syntetyczne)");
  await expect(table).toContainText("Technik programista");
  await expect(page.locator("#compare-warnings")).toContainText("niezweryfikowana");
  await page.getByRole("button", { name: "Usuń z porównania: Technikum Testowe nr 2: Technik programista - mat (ang - niem)" }).click();
  await expect(page.locator("#compare-status")).toContainText("Porównanie: 1 pozycji");

  await page.locator("#tab-list").click();
  await expect(page.getByRole("button", { name: /Ustaw jako punkt B/ })).toHaveCount(0);
});

test("comparison splits the threshold into coloured min, med and max rows with notes", async ({ page }) => {
  const data = JSON.parse(await fixture("classes"));
  const patch = (id: string, values: Record<string, unknown>) => Object.assign(data.records.find((r: { class_id: string }) => r.class_id === id), values);
  patch("c-1a-2026", { min_points: 99.5, median_points: 150, max_points: 200 });
  patch("c-orphan-2026", { min_points: 100 });
  patch("c-tech-2026", { min_points: 590, median_points: 670, max_points: 830, points_scale: null, points_note: "powyżej 200 pkt: skala nieznana" });
  await page.route("**/data/classes.json", (route) => route.fulfill({ contentType: "application/json", body: JSON.stringify(data) }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.goto("/");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 4 z 4");
  for (const name of ["1A - (O) - mat, geo, ang (ang - niem)", "1A - (O) - pol, hist", "1C - (S) - mat, fiz, ang", "Technik programista - mat (ang - niem)"]) {
    await page.getByLabel(`Porównaj: ${name}`, { exact: true }).check();
  }
  await page.locator("#compare-open").click();
  const table = page.locator("#compare-table");
  const cells = (label: string) => table.getByRole("row", { name: new RegExp(`^${label}`) }).getByRole("cell");
  await expect(cells("Próg min")).toHaveText(["99,5", "—*", "590*", "100"]);
  await expect(cells("Próg med")).toHaveText(["150", "—*", "670*", "—"]);
  await expect(cells("Próg max")).toHaveText(["200", "—*", "830*", "—"]);

  const colour = (css: string) => page.evaluate((value) => {
    const probe = document.createElement("div");
    probe.style.background = value;
    document.body.append(probe);
    const result = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return result;
  }, css);
  const transparent = "rgba(0, 0, 0, 0)";
  await expect(cells("Próg min").nth(0)).toHaveCSS("color", "rgb(0, 0, 0)");
  await expect(cells("Próg min").nth(0)).toHaveCSS("background-color", transparent);
  await expect(cells("Próg min").nth(3)).toHaveCSS("background-color", await colour("hsl(130 75% 87%)"));
  await expect(cells("Próg med").nth(0)).toHaveCSS("background-color", await colour("hsl(50 75% 87%)"));
  await expect(cells("Próg max").nth(0)).toHaveCSS("background-color", await colour("hsl(0 75% 87%)"));
  await expect(cells("Próg med").nth(3)).toHaveCSS("background-color", transparent);
  await expect(cells("Próg max").nth(2)).toHaveCSS("background-color", transparent);
  await expect(cells("Próg max").nth(2)).toHaveAttribute("aria-describedby", "compare-notes");

  const notes = page.locator("#compare-notes");
  await expect(notes).toContainText("Rodzaj progu: zakwalifikowanych (kolumny 1, 4); przyjętych (kolumna 3).");
  await expect(notes).toContainText("Kolumna 2 (Liceum Testowe nr 1: 1C - (S) - mat, fiz, ang): uwaga ze źródła: Laureat.");
  await expect(notes).toContainText("uwaga ze źródła: powyżej 200 pkt: skala nieznana.");
  await expect(page.locator("#compare-legend")).toBeVisible();
  await expect(page.locator("#compare-warnings")).toContainText("zakwalifikowanych i przyjętych");
});

test("keeps comparison selections after reload, removal, and clearing", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.goto("/");

  const first = page.getByLabel("Porównaj: 1A - (O) - mat, geo, ang (ang - niem)", { exact: true });
  const second = page.getByLabel(/^Porównaj: 1B - \(D\)/);
  await first.check();
  await expect(page.locator("#comparison-storage-status")).toContainText("zapisano lokalnie");
  await second.check();
  await expect(page.locator("#comparison-storage-status")).toContainText("zapisano lokalnie");

  await page.reload();
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 4 z 4");
  await expect(page.getByLabel("Porównaj: 1A - (O) - mat, geo, ang (ang - niem)", { exact: true })).toBeChecked();
  await expect(page.getByLabel(/^Porównaj: 1B - \(D\)/)).toBeChecked();

  await page.locator("#compare-open").click();
  await page.getByRole("button", { name: /^Usuń z porównania: Liceum Testowe nr 1: 1A/ }).click();
  await expect(page.locator("#comparison-storage-status")).toContainText("zapisano lokalnie");
  await page.reload();
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 4 z 4");
  await expect(page.getByLabel("Porównaj: 1A - (O) - mat, geo, ang (ang - niem)", { exact: true })).not.toBeChecked();
  await expect(page.getByLabel(/^Porównaj: 1B - \(D\)/)).toBeChecked();

  await page.locator("#tray-clear").click();
  await expect(page.locator("#comparison-storage-status")).toContainText("zapisano lokalnie");
  await page.reload();
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 4 z 4");
  await expect(page.locator('#schools-list input[type="checkbox"][aria-label^="Porównaj:"]:checked')).toHaveCount(0);
});

test("compares more than six classes with panel scrolling and exports an XLSX workbook", async ({ page }) => {
  const classes = JSON.parse(await fixture("classes"));
  const template = classes.records.find((record: { class_id: string }) => record.class_id === "c-1a-2026");
  for (let index = 1; index <= 4; index++) {
    classes.records.push({
      ...template,
      class_id: `c-extra-${index}`,
      class_code: `D${index}`,
      class_label_raw: `Dodatkowy oddział ${index}`,
    });
  }
  await page.route("**/data/classes.json", (route) => route.fulfill({ contentType: "application/json", body: JSON.stringify(classes) }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.goto("/");
  const checkboxes = page.locator('#schools-list input[type="checkbox"][aria-label^="Porównaj:"]');
  await expect(checkboxes).toHaveCount(11);
  for (let index = 0; index < 7; index++) await checkboxes.nth(index).check();
  await expect(page.locator("#comparison-storage-status")).toContainText("zapisano lokalnie");
  await page.locator("#compare-open").click();
  await expect(page.locator("#compare-status")).toContainText("Porównanie: 7 pozycji");
  const comparisonColors = await page.locator("#compare-head th[scope=col]").evaluateAll((headers) =>
    headers.map((header) => getComputedStyle(header).borderTopColor));
  expect(new Set(comparisonColors).size).toBe(7);
  const schoolPanel = page.locator("#schools");
  await expect(schoolPanel).toHaveCSS("overflow-y", "auto");
  await expect.poll(() => schoolPanel.evaluate((element) => element.scrollHeight > element.clientHeight)).toBe(true);
  const comparisonScroll = page.locator("#compare-scroll");
  await expect(comparisonScroll).toHaveCSS("overflow-y", "hidden");
  await expect.poll(() => comparisonScroll.evaluate((element) => element.scrollHeight <= element.clientHeight)).toBe(true);
  await expect(page.locator("#compare-scroll-right")).toBeEnabled();

  await page.locator("#compare-scroll-right").click();
  await expect.poll(() => page.locator("#compare-scroll").evaluate((element) => element.scrollLeft)).toBeGreaterThan(0);

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.locator("#compare-export").click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/\.xlsx$/);
  const path = await download.path();
  if (!path) throw new Error("Excel export did not create a downloadable file.");
  const bytes = await readFile(path);
  expect(bytes.subarray(0, 2).toString()).toBe("PK");
});

test("reports malformed saved comparison data visibly without restoring it", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.goto("/");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 4 z 4");
  await page.evaluate(async () => {
    const database = await new Promise<IDBDatabase>((resolve, reject) => {
      const request = indexedDB.open("mazowian-highschool", 1);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error ?? new Error("Could not open IndexedDB."));
    });
    await new Promise<void>((resolve, reject) => {
      const transaction = database.transaction("comparison", "readwrite");
      transaction.objectStore("comparison").put(["not-a-comparison-key"], "selected-classes");
      transaction.oncomplete = () => resolve();
      transaction.onabort = () => reject(transaction.error ?? new Error("Could not seed IndexedDB."));
      transaction.onerror = () => reject(transaction.error ?? new Error("Could not seed IndexedDB."));
    });
    database.close();
  });
  await page.reload();
  await expect(page.locator("#comparison-storage-status")).toContainText("Zapisane porównanie ma nieprawidłowy format");
  await expect(page.locator('#schools-list input[type="checkbox"][aria-label^="Porównaj:"]:checked')).toHaveCount(0);
});

test("reports IndexedDB read and write failures visibly", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, "indexedDB", { configurable: true, value: undefined });
  });
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.goto("/");

  await expect(page.locator("#comparison-storage-status")).toContainText("Nie można odczytać zapisanego porównania");
  await page.getByLabel("Porównaj: 1A - (O) - mat, geo, ang (ang - niem)", { exact: true }).check();
  await expect(page.locator("#comparison-storage-status")).toContainText("Nie udało się zapisać porównania");
});

test("the filters and the map columns collapse independently and the choice is remembered", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.route("**/data/manifest.json", (route) => route.fulfill({ json: { version: "v1", demo: true, source_details: [] } }));
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/");
  await expect(page.locator(".filters")).toBeVisible();
  await expect(page.locator(".side")).toBeVisible();
  await page.getByRole("button", { name: "Ukryj filtry" }).click();
  await expect(page.locator(".filters")).toBeHidden();
  await expect(page.locator(".side")).toBeVisible();
  await page.getByRole("button", { name: "Ukryj mapę i porównanie" }).click();
  await expect(page.locator(".side")).toBeHidden();
  await page.reload();
  await expect(page.locator(".filters")).toBeHidden();
  await expect(page.locator(".side")).toBeHidden();
  await page.getByRole("button", { name: "Pokaż filtry" }).click();
  await expect(page.locator(".filters")).toBeVisible();
  await expect(page.locator(".side")).toBeHidden();
});

test("column toggles sit in their own rails and collapsing does not widen the page", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.route("**/data/manifest.json", (route) => route.fulfill({ json: { version: "v1", demo: true, source_details: [] } }));
  await page.setViewportSize({ width: 848, height: 900 });
  await page.goto("/");
  const noOverflow = () => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);
  const left = await page.locator("#toggle-filters").boundingBox();
  const results = await page.locator("#schools").boundingBox();
  expect(left!.x + left!.width).toBeLessThanOrEqual(results!.x);
  const right = await page.locator("#toggle-side").boundingBox();
  const side = await page.locator(".side").boundingBox();
  expect(right!.x).toBeGreaterThanOrEqual(side!.x + side!.width);
  expect(await noOverflow()).toBe(true);
  await page.getByRole("button", { name: "Ukryj mapę i porównanie" }).click();
  expect(await noOverflow()).toBe(true);
  await page.getByRole("button", { name: "Ukryj filtry" }).click();
  expect(await noOverflow()).toBe(true);
});

test("clicking a school name zooms the map to it, opens its popup and reopens a collapsed side column", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/");
  await page.getByLabel(/^Porównaj: 1A - \(O\) - mat/).check();
  await page.getByRole("button", { name: "Ukryj mapę i porównanie" }).click();
  await expect(page.locator(".side")).toBeHidden();
  await page.locator("#tab-compare").click();
  await page.locator("#compare-head").getByRole("button", { name: /^Pokaż na mapie: Liceum Testowe nr 1$/ }).click();
  await expect(page.locator(".side")).toBeVisible();
  await expect(page.locator(".maplibregl-popup")).toContainText("Liceum Testowe nr 1");
  await page.locator("#tray-list").getByRole("button", { name: /^Pokaż na mapie: / }).first().click();
  await expect(page.locator(".maplibregl-popup")).toHaveCount(1);
  // The map flies to the school: its popup anchor ends up at the centre of the map.
  await expect.poll(async () => {
    const [popup, map] = await Promise.all([page.locator(".maplibregl-popup-tip").boundingBox(), page.locator("#map").boundingBox()]);
    return popup && map ? Math.abs(popup.x + popup.width / 2 - (map.x + map.width / 2)) + Math.abs(popup.y + popup.height - (map.y + map.height / 2)) : 999;
  }).toBeLessThan(6);
});

test("a compared school without coordinates is not a map action and says why", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.goto("/");
  await page.getByLabel("Porównaj: 1A - (O) - mat, geo, ang (ang - niem)", { exact: true }).check();
  await page.getByLabel("Porównaj: 1A - (O) - pol, hist", { exact: true }).check();
  await page.locator("#tab-compare").click();
  const missing = page.locator("#compare-head th").filter({ hasText: "unknown-school-9" });
  await expect(missing).toContainText("brak lokalizacji");
  await expect(missing.getByRole("button", { name: /^Pokaż na mapie/ })).toHaveCount(0);
});