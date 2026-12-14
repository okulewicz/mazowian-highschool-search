import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

const fixture = (name: string) => readFile(new URL(`./fixtures/${name}.synthetic.json`, import.meta.url), "utf8");

test("lists classes, labels thresholds and filters; travel time comes from the routing API", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  let routingBodies = 0;
  await page.route("**/otp/gtfs/v1", async (route) => {
    routingBodies++;
    const start = "2026-12-14T07:55:00+01:00", end = "2026-12-14T08:35:00+01:00";
    await route.fulfill({ contentType: "application/json", body: JSON.stringify({ data: { planConnection: { edges: [
      { node: { start, end, generalizedCost: 1000, legs: [{ mode: "WALK", from: { name: "A" }, to: { name: "B" }, route: null, legGeometry: null }] } },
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
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21.0");
  await page.locator("#departure").fill("2026-12-14T07:55");
  await page.locator("#compute-travel").click();
  await expect(list).toContainText("Dojazd (szacunek OTP): 40 min.");
  await expect(page.locator("#travel-status")).toContainText("Obliczono dojazd dla 2 szkół");
  expect(routingBodies).toBe(2);
  await page.locator("#f-travel").fill("30");
  await expect(list).not.toContainText("Liceum Testowe nr 1");
  await expect(list).toContainText("Technikum Testowe nr 2");
  await page.locator("#from-lat").fill("52.24");
  await expect(list).toContainText("Liceum Testowe nr 1");
  await expect(list).toContainText("Dojazd: nie obliczono.");
});

test("says so when the classes artifact is not published", async ({ page }) => {
  await page.route("**/data/classes.json", (route) => route.fulfill({ status: 404, body: "" }));
  await page.goto("/");
  await expect(page.locator("#schools-status")).toContainText("Brak opublikowanych danych o klasach");
});

test("filters by profile tags and subjects, compares classes side by side and sets a school as point B", async ({ page }) => {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  const queries: string[] = [];
  await page.route("**/otp/gtfs/v1", async (route) => {
    queries.push(route.request().postData() ?? "");
    const start = "2026-12-14T07:55:00+01:00", end = "2026-12-14T08:35:00+01:00";
    await route.fulfill({ contentType: "application/json", body: JSON.stringify({ data: { planConnection: { edges: [
      { node: { start, end, generalizedCost: 1000, legs: [{ mode: "WALK", from: { name: "A" }, to: { name: "B" }, route: null, legGeometry: null }] } },
    ] } } }) });
  });
  await page.goto("/");
  const list = page.locator("#schools-list");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 4 z 4");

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
  await expect(page.locator("#compare-status")).toContainText("Porównanie: 2 z 6");
  await expect(table).toContainText("Próg zakwalifikowanych 2026: min 150,5, mediana 171,25, max 190");
  await expect(table).toContainText("Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych progów. Znasz je? Zgłoś w issue");
  await expect(table.getByRole("link", { name: "Zgłoś w issue" })).toHaveAttribute("href", /issues\/121$/);
  await expect(table).toContainText("Źródło: synthetic-fixture (dane syntetyczne)");
  await expect(table).toContainText("Technik programista");
  await expect(page.locator("#compare-warnings")).toContainText("niezweryfikowana");
  await page.getByRole("button", { name: "Usuń z porównania: Technikum Testowe nr 2: Technik programista - mat (ang - niem)" }).click();
  await expect(page.locator("#compare-status")).toContainText("Porównanie: 1 z 6");

  await page.locator("#tab-list").click();
  await page.getByRole("button", { name: "Ustaw jako punkt B: Liceum Testowe nr 1" }).click();
  await expect(page.locator("#to-lat")).toHaveValue("52.240000");
  await expect(page.locator("#to-lon")).toHaveValue("20.980000");
  await expect(page.locator("#to-status")).toContainText("Ustawiono punkt B: Liceum Testowe nr 1");
  await expect(page.getByRole("button", { name: /Ustaw jako punkt B: Technikum/ })).toHaveCount(0);
  await page.locator("#from-lat").fill("52.23");
  await page.locator("#from-lon").fill("21.0");
  await page.locator("#departure").fill("2026-12-14T07:55");
  await page.getByRole("button", { name: "Wyznacz trasę" }).click();
  await expect(page.locator("#status")).toContainText("Czas podróży: 40 min.");
  expect(queries.at(-1)).toContain("52.24");
});
