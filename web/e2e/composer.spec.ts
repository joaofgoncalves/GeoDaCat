import { expect } from "@playwright/test";
import { check, openWithData, test } from "./helpers";

test("a map is made from a dataset, changed, and exported", async ({ page, server }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openWithData(page, server);
  await page.getByRole("option", { name: /^Raster DTM_25m_2021/ }).click();
  await page.getByRole("button", { name: "Make a map" }).click();

  const view = page.getByRole("region", { name: /^Page of/ });
  await expect(view.locator(".page-frame img")).toBeVisible({ timeout: 30_000 });
  await expect(view.getByRole("button", { name: "Scale bar" })).toBeVisible();
  await check(page, "the composer");

  // Another layer, from the catalogue.
  await page.getByRole("button", { name: "Add layer" }).click();
  await page.getByLabel("Search the catalogue").fill("Parcels");
  await page.getByRole("checkbox", { name: /Parcels/ }).check();
  await page.getByRole("button", { name: "Add 1 layer" }).click();
  await expect(page.getByRole("button", { name: "Move Parcels down" })).toBeEnabled();

  // The title, by mouse and by keyboard, and back again.
  await view.getByRole("button", { name: "Title" }).click();
  await page.getByLabel("Text", { exact: true }).fill("Relief and parcels");
  await expect(page.getByRole("button", { name: "Relief and parcels" })).toBeVisible();
  await view.getByRole("button", { name: "Title" }).press("ArrowRight");
  await expect(page.getByLabel("Across (mm)")).toHaveValue("1");
  await page.getByTitle("Undo (Ctrl+Z)").click(); // a notice may offer an undo of its own
  await expect(page.getByLabel("Across (mm)")).toHaveValue("0");
  await expect(page.getByRole("status").filter({ hasText: "Saved" })).toBeVisible();

  // The map moves with the keys and zooms by round scales.
  const map = view.getByRole("button", { name: /^Map\./ });
  await map.click();
  const scale = page.getByLabel("Scale", { exact: true });
  const before = await scale.inputValue();
  await map.press("-");
  await expect(scale).not.toHaveValue(before);
  await map.press("ArrowLeft");
  await expect(page.getByRole("status").filter({ hasText: "Saved" })).toBeVisible();

  await page.getByRole("button", { name: "Export", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Export", exact: true }).click();
  await expect(dialog.getByRole("link", { name: "Save the file" })).toBeVisible({
    timeout: 60_000,
  });
  await check(page, "the export");
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "All maps" }).click();
  await expect(page.getByRole("button", { name: /^DTM_25m_2021/ })).toBeVisible();
  await check(page, "the list of maps");
});

test("the composer is as easy to read in the dark look", async ({ page, server }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openWithData(page, server);
  await page.getByRole("button", { name: "More", exact: true }).click();
  await page.getByRole("menuitemradio", { name: "Dark" }).click();
  await page.getByRole("button", { name: "Maps", exact: true }).click();
  await page.getByRole("button", { name: "New map" }).click();
  await expect(page.getByRole("region", { name: /^Page of/ })).toBeVisible();
  await expect(page.getByText("No layers yet.")).toBeVisible();
  await check(page, "the dark composer");
});
