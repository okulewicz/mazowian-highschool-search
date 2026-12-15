import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

const fixture = (name: string) => readFile(new URL(`./fixtures/${name}.synthetic.json`, import.meta.url), "utf8");

test.beforeEach(async ({ page }) => {
  await page.route("**/sources/manifest.json", (route) => route.fulfill({ json: { sources: [
    { kind: "static-gtfs", id: "warsaw", service_valid_from: "2026-12-14", service_valid_to: "2027-01-11" },
  ] } }));
});

test("collapsed filters fit common desktop viewports without wrapping their labels", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.route("**/data/manifest.json", (route) => route.fulfill({ json: { version: "v1", demo: true, source_details: [] } }));
  await page.goto("/");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 4 z 4");
  await expect(page.locator("#data-label")).toContainText("Dane demonstracyjne");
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
  }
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

  await page.locator("#route-panel summary").click();
  await expect(page.locator("#arrival")).toHaveValue("07:50");
  await expect(page.locator("#arrival-date-note")).toContainText("2026-12-15");
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21.0");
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
  await page.locator("#from-lat").fill("52.24");
  await expect.poll(() => routingBodies).toBe(8);
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazdy komunikacją i rowerem");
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
  await page.locator("#route-panel summary").click();
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21.0");
  await page.locator("#mode").selectOption("bike");
  await expect(cells("Dojazd komunikacją")).toHaveText(["34 min (bez przesiadek)", "34 min (bez przesiadek)"]);
  await expect(cells("Dojazd rowerem")).toHaveText(["18 min", "18 min"]);
  await page.locator("#compare-travel").click();
  await expect(cells("Dojazd komunikacją")).toHaveText(["34 min (bez przesiadek)", "34 min (bez przesiadek)"]);
  await expect(cells("Dojazd rowerem")).toHaveText(["18 min", "18 min"]);
  await expect(page.locator("#tray-status")).toHaveText("Liceum Testowe nr 1: 18 min.");
  await expect(page.locator("#tray-list li").first()).toContainText("18 min");
  await expect(table.getByRole("rowheader", { name: "Dojazd", exact: true })).toHaveCount(0);
  await expect(table).not.toContainText("OTP");
  await page.locator("#compare-travel").click();
  expect(modes).toEqual(["transit", "bike", "transit", "bike"]);
  expect(maxPending).toBe(1);
  await page.locator("#arrival").fill("08:00");
  await expect.poll(() => modes.length).toBe(8);
  await expect(cells("Dojazd komunikacją")).toHaveText(["34 min (bez przesiadek)", "34 min (bez przesiadek)"]);
  await expect(cells("Dojazd rowerem")).toHaveText(["18 min", "18 min"]);
  await expect(page.locator("#tray-status")).toBeEmpty();
});

test("says so when the classes artifact is not published", async ({ page }) => {
  await page.route("**/data/classes.json", (route) => route.fulfill({ status: 404, body: "" }));
  await page.goto("/");
  await expect(page.locator("#schools-status")).toContainText("Brak opublikowanych danych o klasach");
});

test("shows sourced thresholds in the archive and keeps a historical comparison selection", async ({ page }) => {
  const classes = JSON.parse(await fixture("classes"));
  const schoolId = "wola-liceum-testowe-1";
  classes.records = classes.records.filter((row: { school_id: string }) => row.school_id !== schoolId);
  const sourceUrl = "https://example.org/official?year=2025%2F2026";
  classes.records.push({
    school_id: schoolId, class_id: "archive-a", class_label_raw: "Dawny profil testowy",
    school_year: "2025/2026", id_status: "confirmed", min_points: 127.5, points_kind: "przyjeci", points_year: 2025,
    source: "piaseczno-thresholds-school-2025-2026", source_kind: "official_public", source_url: sourceUrl,
  });
  await page.route("**/data/classes.json", (route) => route.fulfill({ json: classes }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.goto("/");
  await expect(page.locator(`[data-id="${schoolId}"]`)).toContainText("Brak opublikowanej aktualnej oferty.");
  const archive = page.locator(".historical-thresholds").filter({ hasText: "Dawny profil testowy" });
  await expect(archive).toContainText("Próg przyjętych 2025: min 127,5.");
  await expect(archive.getByRole("link", { name: "źródło" })).toHaveAttribute("href", sourceUrl);
  const checkbox = archive.getByRole("checkbox", { name: "Porównaj: Dawny profil testowy" });
  await checkbox.check();
  await expect(page.locator("#tray-list")).toContainText("Dawny profil testowy");
  await expect(page.getByText("Wybrane klasy zapisano lokalnie w tej przeglądarce.")).toBeVisible();
  await page.reload();
  await expect(checkbox).toBeChecked();
  await page.locator("#compare-open").click();
  const table = page.locator("#compare-table");
  await expect(table.getByRole("row", { name: /^Próg 2025 min/ })).toContainText("127,5");
  await expect(table.getByRole("row", { name: /^Źródło danych/ }).getByRole("link", { name: "źródło" }))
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
  await page.locator("#route-panel summary").click();
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21.0");
  await expect(page.locator("#travel-status")).toContainText("Nie można obliczyć dojazdu bez dostępnego dnia");
  await page.locator("#to-lat").fill("52.24");
  await page.locator("#to-lon").fill("20.98");
  await page.getByRole("button", { name: "Wyznacz trasę" }).click();
  await expect(page.locator("#status")).toContainText("Nie można ustalić daty przyjazdu");
  expect(routingRequests).toBe(0);
});

test("filters by profile tags and subjects, compares classes side by side and sets a school as point B", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  const queries: string[] = [];
  await page.route("**/otp/gtfs/v1", async (route) => {
    const body = route.request().postData() ?? "";
    queries.push(body);
    const bike = body.includes("direct: [BICYCLE]");
    const start = bike ? "2026-12-15T06:35:00Z" : "2026-12-15T06:15:00Z";
    const end = "2026-12-15T06:55:00Z";
    await route.fulfill({ contentType: "application/json", body: JSON.stringify({ data: { planConnection: { edges: [
      { node: { start, end, generalizedCost: 1000, legs: [{ mode: bike ? "BICYCLE" : "BUS", from: { name: "A" }, to: { name: "B" }, route: bike ? null : { shortName: "1" }, legGeometry: null }] } },
    ] } } }) });
  });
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
  await expect(table.getByRole("row", { name: /^Próg 2026 min/ })).toContainText("150,5");
  await expect(table.getByRole("row", { name: /^Próg 2026 med/ })).toContainText("171,25");
  await expect(table.getByRole("row", { name: /^Próg 2026 max/ })).toContainText("190");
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
  await page.getByRole("button", { name: "Ustaw jako punkt B: Liceum Testowe nr 1" }).click();
  await expect(page.locator("#to-lat")).toHaveValue("52.240000");
  await expect(page.locator("#to-lon")).toHaveValue("20.980000");
  await expect(page.locator("#to-status")).toContainText("Ustawiono punkt B: Liceum Testowe nr 1");
  await expect(page.getByRole("button", { name: /Ustaw jako punkt B: Technikum/ })).toHaveCount(0);
  await page.locator("#arrival").fill("07:55");
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21.0");
  await expect(page.locator("#travel-progress")).toHaveJSProperty("value", 4);
  await page.getByRole("button", { name: "Wyznacz trasę" }).click();
  await expect(page.locator("#status")).toContainText("Czas podróży: 40 min.");
  expect(JSON.parse(queries.at(-1) ?? "{}").query).toContain('latestArrival: "2026-12-15T06:55:00.000Z"');
  expect(queries.at(-1)).toContain("52.24");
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
  await expect(cells("Próg 2026 min")).toHaveText(["99,5", "100", "—*", "590*"]);
  await expect(cells("Próg 2026 med")).toHaveText(["150", "—", "—*", "670*"]);
  await expect(cells("Próg 2026 max")).toHaveText(["200", "—", "—*", "830*"]);

  const colour = (css: string) => page.evaluate((value) => {
    const probe = document.createElement("div");
    probe.style.background = value;
    document.body.append(probe);
    const result = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return result;
  }, css);
  const transparent = "rgba(0, 0, 0, 0)";
  await expect(cells("Próg 2026 min").nth(0)).toHaveCSS("color", "rgb(0, 0, 0)");
  await expect(cells("Próg 2026 min").nth(0)).toHaveCSS("background-color", transparent);
  await expect(cells("Próg 2026 min").nth(1)).toHaveCSS("background-color", await colour("hsl(130 75% 87%)"));
  await expect(cells("Próg 2026 med").nth(0)).toHaveCSS("background-color", await colour("hsl(50 75% 87%)"));
  await expect(cells("Próg 2026 max").nth(0)).toHaveCSS("background-color", await colour("hsl(0 75% 87%)"));
  await expect(cells("Próg 2026 med").nth(1)).toHaveCSS("background-color", transparent);
  await expect(cells("Próg 2026 max").nth(3)).toHaveCSS("background-color", transparent);
  await expect(cells("Próg 2026 max").nth(3)).toHaveAttribute("aria-describedby", "compare-notes");

  const notes = page.locator("#compare-notes");
  await expect(notes).toContainText("Rodzaj progu: zakwalifikowanych (kolumny 1, 2); przyjętych (kolumna 4).");
  await expect(notes).toContainText("Kolumna 3 (Liceum Testowe nr 1: 1C - (S) - mat, fiz, ang): uwaga ze źródła: Laureat.");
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