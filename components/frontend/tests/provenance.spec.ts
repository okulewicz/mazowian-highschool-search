import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

const fixture = (name: string) => readFile(new URL(`./fixtures/${name}.synthetic.json`, import.meta.url), "utf8");

const schoolManifest = (demo: boolean) => JSON.stringify({
  version: "v1", distribution: null, ...(demo ? { demo: true } : {}),
  source_details: [{
    id: "warsaw-plan-2026-2027", title: "Plan naboru do klas pierwszych", publisher: "m.st. Warszawa",
    label: "planu naboru m.st. Warszawy 2026/27", kind: "official_public", source_url: "https://edukacja.um.warszawa.pl/plan-naboru",
    retrieved_at: "2026-12-14T10:00:00Z", edition: "2026/2027", points_kind: null, terms_status: "unconfirmed", distribution: null,
    processing: "Dane wyodrębniono i znormalizowano.",
  }],
});

async function open(page: import("@playwright/test").Page, demo: boolean) {
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.route("**/data/manifest.json", (route) => route.fulfill({ contentType: "application/json", body: schoolManifest(demo) }));
  await page.route("**/sources/manifest.json", (route) => route.fulfill({ contentType: "application/json", body: JSON.stringify({ sources: [
    { id: "wkd", kind: "static-gtfs", license: "CC0-1.0", attribution: "Warszawska Kolej Dojazdowa; GTFS: Mikołaj Kuranowski",
      source_url: "https://mkuran.pl/gtfs/wkd.zip", retrieved_at: "2026-12-13T00:41:50Z", service_valid_to: "2026-12-12" },
  ] }) }));
  await page.goto("/");
}

test("the prototype banner is always visible and the sources panel lists origin, terms and attributions", async ({ page }) => {
  await open(page, false);
  await expect(page.locator("#prototype-banner")).toContainText("prototyp, nie oficjalny serwis naboru");
  await expect(page.locator("#prototype-banner")).toContainText("źródła w stopce");
  await expect(page.locator("#data-label")).toHaveText("Warunki ponownego użycia danych szkolnych są niepotwierdzone.");
  await expect(page.getByRole("complementary", { name: "Wesprzyj autora" })).toContainText("Pomóż autorowi!");
  const supportLink = page.getByRole("link", { name: /Postaw mi kawę/ });
  await expect(supportLink).toHaveAttribute("href", "https://buycoffee.to/okulewicz");
  await expect(supportLink).toBeInViewport();
  await page.getByRole("link", { name: "Źródła danych" }).click();
  const panel = page.locator("#data-sources");
  await expect(panel).toBeVisible();
  await expect(panel).toContainText("m.st. Warszawa");
  await expect(panel).toContainText("niepotwierdzone");
  await expect(panel).toContainText("Dane wyodrębniono i znormalizowano.");
  await expect(panel).toContainText("oficjalne dane publiczne");
  await expect(panel.getByRole("link", { name: "https://edukacja.um.warszawa.pl/plan-naboru" })).toBeVisible();
  await expect(panel).toContainText("Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych progów. Znasz je? Zgłoś w issue");
  await expect(panel).toContainText("Warszawska Kolej Dojazdowa");
  await expect(panel).toContainText("© OpenStreetMap contributors");
  await expect(page.locator("#schools-list")).toContainText("Źródło: synthetic-fixture (dane syntetyczne)");
  await page.setViewportSize({ width: 375, height: 812 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await expect(supportLink).toBeInViewport();
});

test("demo data is labelled as synthetic", async ({ page }) => {
  await open(page, true);
  await expect(page.locator("#data-label")).toContainText("Dane demonstracyjne (syntetyczne)");
});
