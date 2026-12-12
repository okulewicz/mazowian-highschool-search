const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    const tile = page.waitForResponse(
      (response) => response.url().includes("/tiles/map.pmtiles") && response.status() === 206,
      { timeout: 60000 },
    );
    await page.goto("http://frontend.test:8080/");
    await tile;
    await page.locator("#map canvas").waitFor({ state: "visible" });
    await page.locator("#from-lat").fill("52.23");
    await page.locator("#from-lon").fill("21.0");
    await page.locator("#to-lat").fill("52.23");
    await page.locator("#to-lon").fill("21.01");
    await page.locator("#mode").selectOption("walk");
    await page.getByRole("button", { name: "Wyznacz trasę" }).click();
    await page.waitForFunction(
      () => /Czas podróży: \d+ min/.test(document.querySelector("#status").textContent),
      null,
      { timeout: 60000 },
    );
    await page.locator("#legs li").first().waitFor({ state: "visible" });
    await page.waitForFunction(() => document.querySelector("#schedule-validity").textContent.includes("wkd:"));
    await page.getByText("Źródła i atrybucje danych").click();
    await page.waitForFunction(() => document.querySelector("#sources").textContent.includes("wkd"));
    console.log("Regional map, attribution and walking route are working.");
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
