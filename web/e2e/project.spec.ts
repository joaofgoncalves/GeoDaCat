import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect } from "@playwright/test";
import { addFolder, openWithData, test } from "./helpers";

const layer = (name: string, source: string, provider = "ogr") =>
  `<maplayer type="vector"><layername>${name}</layername><provider>${provider}</provider>` +
  `<datasource>${source}</datasource></maplayer>`;

const PROJECT = `<qgis version="3.44.1"><title>Town plan</title>
  <projectCrs><spatialrefsys><authid>EPSG:3763</authid></spatialrefsys></projectCrs>
  <projectlayers>
  ${layer("Plots of land", "../Câmara/Town hall/Town.gpkg|layername=Parcels")}
  ${layer("Old paths", "../Câmara/Town hall/Paths.shp")}
  ${layer("Owners", "dbname='gis' host=db.example.org password='hidden' table=\"town\".\"owners\" (geom)", "postgres")}
  </projectlayers></qgis>`;

test("a GIS project leads to its data and back", async ({ page, server }) => {
  await openWithData(page, server);
  const folder = resolve(server.work, "Plans");
  mkdirSync(folder, { recursive: true });
  writeFileSync(resolve(folder, "Town plan.qgs"), PROJECT);
  await addFolder(page, folder);
  await expect(page.getByText("9 datasets", { exact: true })).toBeVisible({ timeout: 30_000 });

  await page.getByRole("option", { name: /Town plan/ }).click();
  const details = page.getByRole("region", { name: "Details" });
  await expect(details.getByText("1 layer of this project is not there any more.")).toBeVisible();
  await expect(details.getByText("db.example.org/gis, town.owners")).toBeVisible();
  await expect(details.getByText("hidden")).toHaveCount(0);
  await details.getByRole("button", { name: "Plots of land" }).click();
  await expect(details.getByRole("heading", { name: "Parcels" })).toBeVisible();
  await details.getByRole("button", { name: /Town plan/ }).click();
  await expect(details.getByRole("heading", { name: "Town plan" })).toBeVisible();

  // The next test finds the catalogue as it was.
  await page.getByRole("button", { name: "Actions for Plans" }).click();
  await page.getByRole("menuitem", { name: "Remove…" }).click();
  await page.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(page.getByText("8 datasets", { exact: true })).toBeVisible();
});
