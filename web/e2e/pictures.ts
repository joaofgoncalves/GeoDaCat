/**
 * Makes the pictures of the README from invented data. The map behind them comes from the internet.
 *
 *   pixi run python scripts/e2e_server.py build/try 8748     (in another window)
 *   pixi run web-build; cd web; node e2e/pictures.ts
 */
import { resolve } from "node:path";
import { chromium, type Page } from "@playwright/test";

const SERVER = "http://127.0.0.1:8748";
const SERVICE = "http://127.0.0.1:8758/wms";
const DATA = resolve("../build/try");
const PLACE = resolve("../docs/images");

async function addFolder(page: Page, name: string) {
  await page.request.post("/api/sources", { data: { path: resolve(DATA, name) } });
}

async function addService(page: Page) {
  await page.getByRole("button", { name: "Add a web service" }).click();
  await page.getByLabel("Paste an address").fill(SERVICE);
  await page.getByRole("button", { name: "Look", exact: true }).click();
  await page.getByRole("button", { name: "Add 3 layers" }).click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
}

async function look(page: Page, theme: "light" | "dark") {
  await page.evaluate(
    (name) => localStorage.setItem("geodacat.theme", JSON.stringify(name)),
    theme,
  );
  await page.goto("/");
  await page.reload();
  await page.getByText("Up to date").waitFor();
}

async function take(page: Page, name: string) {
  const notice = page.locator(".toast").getByRole("button", { name: "Close" });
  if (await notice.isVisible()) await notice.click();
  await page.mouse.move(700, 440);
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(2500); // the map fades in
  await page.screenshot({ path: resolve(PLACE, `${name}.png`) });
}

const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({
  baseURL: SERVER,
  viewport: { width: 1500, height: 930 },
  locale: "en-GB",
});
page.setDefaultTimeout(12_000);
await page.goto("/");
const known = await (await page.request.get("/api/sources")).json();
if (known.length === 0) {
  await addFolder(page, "Câmara");
  await addFolder(page, "Satellite");
  await page.reload();
  await addService(page);
}
await page.getByText("Up to date").waitFor();
await page.waitForTimeout(3000); // the last previews

await look(page, "light");
await page.getByRole("button", { name: /^All data/ }).click();
await page.getByRole("option", { name: /Orthophoto_2023/ }).click();
await page.getByRole("button", { name: "More actions" }).click();
await page.getByRole("menuitem", { name: "Show on map" }).click();
await take(page, "overview-light");

await page.getByRole("option", { name: /^Raster DTM_25m_2021/ }).click();
await page.getByRole("button", { name: "Make a map" }).click();
const view = page.getByRole("region", { name: /^Page of/ });
await view.locator(".page-frame img").waitFor();
await page.getByRole("button", { name: "Add layer" }).click();
await page.getByLabel("Search the catalogue").fill("Parcels");
await page.getByRole("checkbox", { name: /Parcels/ }).check();
await page.getByRole("button", { name: "Add 1 layer" }).click();
await view.getByRole("button", { name: "Title" }).click();
await page.getByLabel("Text", { exact: true }).fill("Parcels and relief");
await page.locator(".layer-row .layer-name", { hasText: "Parcels" }).click();
await take(page, "map-light");

await look(page, "dark");
await page.getByRole("option", { name: /S2A_MSIL2A_20230818/ }).click();
await page.getByRole("button", { name: "Look closer" }).click();
const panel = page.getByRole("region", { name: "Image on the map" });
await panel.getByLabel("Show", { exact: true }).selectOption("shortwave");
await panel.getByLabel("Compare with").selectOption({ label: "4 Jun 2023, Sentinel-2" });
await take(page, "compare-dark");
await browser.close();
