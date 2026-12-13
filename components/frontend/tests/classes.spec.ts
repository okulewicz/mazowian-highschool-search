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
  await expect(list).toContainText("Próg zakwalifikowanych 2026: min 150,5, mediana 171,25, max 190");
  await expect(list).toContainText("brak danych - oficjalnych progów nie ma");
  await expect(list).toContainText("Identyfikator wstępny");
  await expect(list.locator("a[href^='javascript']")).toHaveCount(0);

  await page.locator("#f-type").selectOption("technikum");
  await expect(page.locator("#schools-status")).toContainText("Szkoły: 1 z 4");
  await expect(list).toContainText("Technik programista");
  await page.locator("#f-type").selectOption("");
  await page.locator("#f-bilingual").check();
  await expect(list).toContainText("tak (hiszpański)");
  await expect(list).not.toContainText("Technik programista");
  await page.locator("#f-bilingual").uncheck();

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
