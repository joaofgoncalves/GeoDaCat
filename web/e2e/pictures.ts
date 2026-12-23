/**
 * Makes the banner and the pictures of the README from invented data. The map behind them comes
 * from the internet.
 *
 *   pixi run python scripts/make_icons.py lines
 *   pixi run python scripts/e2e_server.py build/try 8748     (in another window)
 *   pixi run web-build; cd web; node e2e/pictures.ts
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { type Browser, chromium, type Page } from "@playwright/test";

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

async function takeBanner(browser: Browser) {
  const read = (path: string) => readFileSync(resolve(path)).toString("base64");
  const font = (weight: number) =>
    `@font-face { font-family: Plex; font-weight: ${weight}; src: url(data:font/woff2;base64,${read(
      `node_modules/@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-${weight}-normal.woff2`,
    )}) }`;
  const lines = read("../build/pictures/lines.svg");
  const page = await browser.newPage({
    viewport: { width: 1280, height: 340 },
    deviceScaleFactor: 1.5,
  });
  await page.setContent(`<style>
    ${font(300)} ${font(400)} ${font(600)}
    body { margin: 0; background: transparent; font-family: Plex; color: #fff }
    div { position: relative; height: 340px; border-radius: 18px; overflow: hidden;
      background: linear-gradient(105deg, #084f57, #0a6670 55%, #0d7580) }
    .lines { position: absolute; width: 1080px; right: -260px; top: -390px; opacity: .34;
      mask-image: linear-gradient(90deg, transparent 29%, #000 56%) }
    .icon { position: absolute; left: 72px; top: 90px; width: 160px; border-radius: 36px;
      box-shadow: 0 0 0 2px #ffffff30, 0 10px 34px #0005 }
    h1, p { position: absolute; left: 280px; margin: 0; line-height: 1; white-space: nowrap }
    h1 { left: 276px; top: 78px; font-size: 82px; font-weight: 600; letter-spacing: -1.5px }
    .name { top: 180px; font-size: 38px; font-weight: 300; color: #cfe6e7 }
    .name b { font-weight: 600; color: #fff }
    .aim { top: 239px; font-size: 19px; color: #bcdcde }
  </style><div>
    <img class="lines" src="data:image/svg+xml;base64,${lines}">
    <img class="icon" src="data:image/svg+xml;base64,${read("public/icon.svg")}">
    <h1>GeoDaCat</h1>
    <p class="name"><b>Geo</b>spatial <b>Da</b>ta <b>Cat</b>alogue</p>
    <p class="aim">Know what spatial data you have, and where on Earth it lies.</p>
  </div>`);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: resolve(PLACE, "banner.png"), omitBackground: true });
  await page.close();
}

const browser = await chromium.launch({ channel: "msedge" });
await takeBanner(browser);
if (process.argv.includes("banner")) {
  await browser.close();
  process.exit();
}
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

await page.getByRole("button", { name: /^2023: / }).click();
await page.getByRole("button", { name: /^Aug 2023: / }).click();
await page.getByRole("button", { name: "Pick a day: To" }).click();
await take(page, "dates-light");
await look(page, "light"); // without filters again

await page.getByRole("button", { name: "Add a web service" }).click();
await page.getByRole("button", { name: /^DGT/ }).click();
const services = page.getByRole("region", { name: "Or choose from the directory" });
await services.getByRole("button", { name: /^Land cover/ }).click();
for (const place of [0, 1, 2]) await services.getByRole("checkbox").nth(place).check();
await take(page, "services-light");
await page.keyboard.press("Escape");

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
