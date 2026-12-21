import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, type Page } from "@playwright/test";
import { addFolder, openWithData, test } from "./helpers";

test.beforeEach(async ({ page, server }) => openWithData(page, server));

test("look into an attribute table", async ({ page }) => {
  await page.getByRole("option", { name: /Parcels/ }).dblclick();
  const table = page.getByRole("region", { name: "Parcels" });
  await expect(table.getByText("503 rows")).toBeVisible();
  const first = table.getByRole("row").nth(1);
  await expect(first).toContainText("Parcel 0-0");

  const byClass = table.getByRole("columnheader", { name: "class" });
  await byClass.getByRole("button", { name: "class", exact: true }).click();
  await byClass.getByRole("button", { name: "class", exact: true }).click();
  await expect(byClass).toHaveAttribute("aria-sort", "descending");
  await expect(first.getByRole("gridcell").nth(1)).toHaveText("3");

  await byClass.getByRole("button", { name: /Summary of/ }).click();
  await expect(page.getByText("Different values")).toBeVisible();
  await page.keyboard.press("Escape");

  await table.getByLabel("Find in this table").fill("PARCEL 0-13");
  await expect(table.getByText("3 rows", { exact: true })).toBeVisible();
  await expect(first).toContainText("Parcel 0-13");
  await first.click();
  await expect(first).toHaveAttribute("aria-selected", "true");
  await table.getByLabel("Find in this table").fill("nothing like this");
  await expect(table.getByText("No row contains this text.")).toBeVisible();

  await page.getByRole("tab", { name: "Results" }).click();
  await expect(page.getByText("8 datasets")).toBeVisible();
  await page.getByRole("button", { name: "Close the table of Parcels" }).click();
  await expect(page.getByRole("tab")).toHaveCount(0);
});

async function download(page: Page, submit: string) {
  // Copies are made at low priority, so that they take longer on a busy computer.
  const arriving = page.waitForEvent("download", { timeout: 30_000 });
  await page.getByRole("button", { name: submit }).click();
  const file = await arriving;
  return { name: file.suggestedFilename(), data: readFileSync(await file.path()) };
}

async function exportAll(page: Page, what: string) {
  await page.getByRole("button", { name: "Export all results" }).click();
  await page.getByRole("menuitem", { name: what }).click();
}

async function exportOne(page: Page, what: string) {
  const details = page.getByRole("region", { name: "Details" });
  await details.getByRole("button", { name: "Export", exact: true }).click();
  await page.getByRole("menuitem", { name: what }).click();
}

test("cut data to an area from a file, and hand it on", async ({ page }) => {
  const ring = [
    [-9.16, 38.74],
    [-9.12, 38.74],
    [-9.12, 38.77],
    [-9.16, 38.77],
    [-9.16, 38.74],
  ];
  const study = JSON.stringify({ type: "Polygon", coordinates: [ring] });
  await page.locator('input[type="file"]').setInputFiles({
    name: "Study area.geojson",
    mimeType: "application/geo+json",
    buffer: Buffer.from(study),
  });
  await expect(page.getByText("Study area").first()).toBeVisible();

  await page.getByRole("option", { name: /Parcels/ }).click();
  await exportOne(page, "Data: cut or convert…");
  const dialog = page.getByRole("dialog", { name: "Copy Parcels" });
  await expect(dialog.getByRole("radio", { name: /Only the search area/ })).toBeChecked();
  await dialog.getByLabel("Vector data as").selectOption("geojson");
  const file = await download(page, "Make the copy");
  expect(file.name).toBe("Parcels.geojson");
  const parcels = JSON.parse(file.data.toString("utf8")).features;
  expect(parcels.length).toBeGreaterThan(0);
  expect(parcels.length).toBeLessThan(503);
  await expect(dialog.getByText(/^Ready, /)).toBeVisible();
  await dialog.getByRole("button", { name: "Close" }).first().click();

  const arriving = page.waitForEvent("download");
  await exportOne(page, "Layers for QGIS");
  expect((await arriving).suggestedFilename()).toMatch(/^geodacat-layers-.+\.qlr$/);
});

test("save a list of the results and of a selection", async ({ page }) => {
  await exportAll(page, "List of datasets…");
  const dialog = page.getByRole("dialog", { name: "Save a list of 8 datasets" });
  await dialog.getByRole("radio", { name: /CSV/ }).check();
  const all = await download(page, "Save");
  expect(all.name).toMatch(/^geodacat-datasets-.+\.csv$/);
  expect(all.data.toString("utf8")).toContain("Orthophoto_2023");
  await expect(page.getByText("The list of 8 datasets was saved.")).toBeVisible();

  await page.getByRole("option", { name: /Roads/ }).click({ modifiers: ["Control"] });
  await page.getByRole("button", { name: "Export the selected datasets" }).click();
  await page.getByRole("menuitem", { name: "List of datasets…" }).click();
  await page.getByRole("radio", { name: /GeoJSON/ }).check();
  const one = JSON.parse((await download(page, "Save")).data.toString("utf8"));
  expect(one.features.map((f: { properties: { name: string } }) => f.properties.name)).toEqual([
    "Roads",
  ]);
});

test("export one image in a printed size, then all", async ({ page }) => {
  await page.getByRole("option", { name: /Roads/ }).click();
  await exportOne(page, "Images…");
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("radio", { name: /PNG/ }).check();
  await dialog.getByLabel("Unit").selectOption("cm");
  await dialog.getByLabel("Longer side").fill("5");
  await dialog.getByLabel("Resolution").fill("300");
  await expect(dialog.getByRole("status")).toContainText("591");
  await dialog.getByLabel("Longer side").fill("500");
  await expect(dialog.getByRole("button", { name: "Export" })).toBeDisabled();
  await dialog.getByLabel("Longer side").fill("5");
  const one = await download(page, "Export");
  expect(one.name).toBe("Roads.png");
  expect(Math.max(one.data.readUInt32BE(16), one.data.readUInt32BE(20))).toBe(591);
  await expect(page.getByText("The image was saved.")).toBeVisible();

  await exportAll(page, "Images…");
  await dialog.getByRole("radio", { name: /JPEG/ }).check();
  await expect(dialog.getByLabel(/^Quality/)).toBeVisible();
  const all = await download(page, "Export 8 images");
  expect(all.name).toBe("GeoDaCat images.zip");
  expect(all.data.subarray(0, 2).toString()).toBe("PK");
  expect(all.data.toString("latin1")).toContain("Orthophoto_2023.jpg");
});

test("a title, a scale bar and a north arrow around the map", async ({ page }) => {
  await page.getByRole("option", { name: /DTM_25m_2021/ }).click();
  await exportOne(page, "Images…");
  const dialog = page.getByRole("dialog");
  const draft = dialog.getByRole("img", { name: "Preview of the image" });
  const shape = () =>
    draft.evaluate((image: HTMLImageElement) => image.naturalWidth / image.naturalHeight);
  await expect.poll(shape).toBe(1); // only the map, which is square

  await dialog.getByLabel("Title", { exact: true }).check();
  await expect(dialog.getByLabel("Text of the title")).toHaveValue("DTM_25m_2021");
  await dialog.getByLabel("Text of the title").fill("Relief of the coast");
  await dialog.getByLabel("Scale bar").check();
  await dialog.getByLabel("North arrow").check();
  await dialog.getByLabel("Coordinate system").check();
  await expect.poll(shape).toBeLessThan(0.9);
  await expect(draft).toHaveAttribute("src", /title=Relief\+of\+the\+coast.*draft=true/);

  await dialog.getByRole("radio", { name: /PNG/ }).check();
  await dialog.getByLabel("Unit").selectOption("px");
  await dialog.getByLabel("Longer side").fill("1200");
  const drawn = await shape();
  const file = await download(page, "Export");
  const [width, height] = [file.data.readUInt32BE(16), file.data.readUInt32BE(20)];
  expect(height).toBe(1200);
  expect(Math.abs(width / height - drawn)).toBeLessThan(0.01); // as the preview promised

  // The choices are remembered, the text of the title is not.
  await page.getByRole("option", { name: /Roads/ }).click();
  await exportOne(page, "Images…");
  await expect(dialog.getByLabel("Scale bar")).toBeChecked();
  await expect(dialog.getByLabel("Text of the title")).toHaveValue("Roads");
  await page.keyboard.press("Escape");

  await exportAll(page, "Images…");
  await expect(dialog.getByLabel("Title (the name of each dataset)")).toBeChecked();
  await expect(dialog.getByRole("img", { name: /^Preview, with / })).toBeVisible();
});

test("a source follows its folder and asks before it gives up many files", async ({
  page,
  server,
}) => {
  const folder = resolve(server.work, "Survey");
  rmSync(folder, { recursive: true, force: true });
  mkdirSync(resolve(folder, "points"), { recursive: true });
  for (let n = 0; n < 24; n++) {
    const geometry = { type: "Point", coordinates: [-9 - n / 100, 38.7] };
    const feature = { type: "Feature", properties: { n }, geometry };
    const text = JSON.stringify({ type: "FeatureCollection", features: [feature] });
    writeFileSync(resolve(folder, "points", `point ${n}.geojson`), text);
  }
  await addFolder(page, folder);
  await expect(page.getByText("32 datasets")).toBeVisible();
  await expect(page.getByText("Up to date")).toBeVisible({ timeout: 30_000 });

  const choose = async (name: string) => {
    await page.getByRole("button", { name: "Actions for Survey" }).click();
    await page.getByRole("menuitem", { name }).click();
  };
  const dialog = page.getByRole("dialog");
  await choose("Options…");
  await dialog.getByLabel("Look for changes").selectOption("Every day");
  await dialog.getByLabel("Time").fill("22:30");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Up to date")).toBeVisible({ timeout: 30_000 });

  renameSync(resolve(folder, "points"), resolve(folder, "stations"));
  await choose("Scan again");
  await choose("Scan history…");
  await expect(dialog).toContainText("at 22:30");
  await expect(dialog).toContainText("24 moved");
  await page.keyboard.press("Escape");

  rmSync(resolve(folder, "stations"), { recursive: true });
  writeFileSync(resolve(folder, "notes.txt"), "so that the folder is not empty");
  await choose("Scan again");
  await page.getByRole("button", { name: "24 files are gone. Were they deleted?" }).click();
  await dialog.getByRole("button", { name: "They were deleted" }).click();
  await page.getByRole("button", { name: "24 files need attention" }).click();
  await dialog.getByRole("button", { name: "Remove these 24 entries…" }).click();
  await dialog.getByRole("button", { name: "Remove entries" }).click();
  await expect(dialog).toContainText("Nothing needs attention.");
  await page.keyboard.press("Escape");
  await expect(page.getByText("8 datasets")).toBeVisible();

  await choose("Remove…");
  await dialog.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(page.getByRole("button", { name: "Actions for Survey" })).toBeHidden();
});
