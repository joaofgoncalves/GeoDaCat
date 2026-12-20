import { resolve } from "node:path";
import { expect } from "@playwright/test";
import { addFolder, check, openWithData, test } from "./helpers";

test("classes have a legend, and terrain its own colours", async ({ page, server }) => {
  await openWithData(page, server);
  await page.getByRole("option", { name: /Land_cover_2018/ }).click();
  await page.getByRole("button", { name: "Look closer" }).click();
  const panel = page.getByRole("region", { name: "Image on the map" });
  await expect(panel.getByRole("listitem")).toHaveCount(6);
  await check(page, "an open image");
  await page.getByRole("option", { name: /^Raster DTM_25m_2021/ }).click();
  await page.getByRole("button", { name: "Look closer" }).click();
  await expect(panel.getByLabel("Colours")).toHaveValue("land");
});

test("a vector layer on the map, coloured by a field, and a measured way", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  await page.getByRole("option", { name: /Parcels/ }).click();
  await page.getByRole("button", { name: "Look closer" }).click();
  const panel = page.getByRole("region", { name: "Layer on the map" });
  await expect(panel.getByText("503 shapes here.")).toBeVisible();
  await panel.getByLabel("Colour by").selectOption("class");
  await expect(panel.getByRole("listitem").first()).toBeVisible();
  const map = page.getByRole("region", { name: "Map of the footprints" });
  await map.click({ position: { x: 380, y: 200 } });
  const attributes = panel.getByRole("region", { name: "Attributes" });
  await expect(attributes.getByText(/^Parcel \d+-\d+$/)).toBeVisible();
  await check(page, "an open layer");
  await panel.getByRole("button", { name: "Close the layer" }).click();
  await expect(panel).toBeHidden();

  await page.getByRole("button", { name: "Measure a length or an area" }).click();
  for (const [x, y] of [
    [300, 120],
    [400, 120],
    [400, 220],
  ])
    await map.click({ position: { x: x ?? 0, y: y ?? 0 } });
  await expect(page.getByText(/^Length .+ km, area .+ km²$/)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByText(/^Length /)).toBeHidden();
});

test("look into a scene, read values, compare two dates", async ({ page, server }) => {
  await openWithData(page, server);
  await addFolder(page, resolve(server.work, "Satellite"));
  await expect(page.getByText("13 datasets")).toBeVisible();
  await expect(page.getByText("Up to date")).toBeVisible({ timeout: 30_000 });

  const tiles: string[] = [];
  page.on("response", (answer) => {
    if (answer.url().includes("/tiles/") && answer.status() === 200) tiles.push(answer.url());
  });
  await page.getByRole("option", { name: /S2A_MSIL2A_20230818/ }).click();
  await page.getByRole("button", { name: "Look closer" }).click();
  const panel = page.getByRole("region", { name: "Image on the map" });
  await expect(panel.getByLabel("Show", { exact: true })).toHaveValue("natural");
  await expect(panel.getByRole("img", { name: "How often each value occurs" })).toBeVisible();
  await expect.poll(() => tiles.length).toBeGreaterThan(0);

  await panel.getByLabel("Show", { exact: true }).selectOption("ndvi");
  await expect(panel.getByLabel("Lowest")).toHaveValue("-0.1");
  await expect.poll(() => tiles.some((url) => url.includes("index=true"))).toBe(true);
  await panel.getByLabel("Colours").selectOption("grey");
  await expect.poll(() => tiles.some((url) => url.includes("ramp=grey"))).toBe(true);

  // Somewhere in the scene, left of the panel.
  await page.getByRole("region", { name: "Map of the footprints" }).click({
    position: { x: 330, y: 200 },
  });
  await expect(panel.getByText("B08, Near infrared", { exact: true })).toBeVisible();
  await expect(panel.getByRole("img", { name: "Reflectance by wavelength" })).toBeVisible();

  await panel.getByLabel("Compare with").selectOption({ label: "4 Jun 2023, Sentinel-2" });
  const line = page.getByRole("slider", { name: /Move the line/ });
  await expect(line).toHaveAttribute("aria-valuenow", "50");
  await line.press("ArrowLeft");
  await expect(line).toHaveAttribute("aria-valuenow", "45");
  const uids = () => new Set(tiles.map((url) => url.split("/datasets/")[1]?.slice(0, 36)));
  await expect.poll(() => uids().size).toBe(2);

  await panel.getByRole("button", { name: "Close the image" }).click();
  await expect(panel).toBeHidden();
  await expect(line).toBeHidden();
});
