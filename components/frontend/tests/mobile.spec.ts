import { devices, expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

// Phone emulation (viewport, touch, mobile user agent); the browser stays Chromium.
test.use({ ...devices["Pixel 5"] });

const fixture = (name: string) => readFile(new URL(`./fixtures/${name}.synthetic.json`, import.meta.url), "utf8");

test("comparison table on a phone keeps a slim label column and a visible data column", async ({ page }) => {
  await page.route("**/sources/manifest.json", (route) => route.fulfill({ json: { snapshot_id: "fixture", sources: [] } }));
  await page.route("**/routing/graph-manifest.json", (route) => route.fulfill({ json: {
    graph_sha256: "a".repeat(64), transport_snapshot_id: "fixture",
  } }));
  await page.route("**/data/classes.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("classes") }));
  await page.route("**/data/schools.json", async (route) => route.fulfill({ contentType: "application/json", body: await fixture("schools") }));
  await page.goto("/");
  await page.getByLabel(/^Porównaj: 1A - \(O\) - mat/).check();
  await page.locator("#compare-open").click();

  const table = page.locator("#compare-table");
  const viewportWidth = page.viewportSize()!.width;
  const labelColumn = await table.locator("tbody th").first().boundingBox();
  const dataColumn = await table.locator("tbody tr").first().getByRole("cell").first().boundingBox();
  expect(labelColumn!.width).toBeLessThanOrEqual(90);
  // The first data column must show a substantial part of itself next to the label column.
  const visibleWidth = Math.min(dataColumn!.x + dataColumn!.width, viewportWidth) - Math.max(dataColumn!.x, labelColumn!.x + labelColumn!.width);
  expect(visibleWidth).toBeGreaterThan(150);
  await expect(table.getByRole("row", { name: /^Dojazd komunikacją / }).getByRole("cell").first()).toHaveText("nie obliczono");
});
