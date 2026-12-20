import { expect } from "@playwright/test";
import { openWithData, test } from "./helpers";

test("draw where a picture belongs, and take it back", async ({ page, server }) => {
  await openWithData(page, server);
  await page.getByRole("button", { name: "Show", exact: true }).click();
  await expect(page.getByText("9 datasets", { exact: true })).toBeVisible();
  await page.getByText("Place on the map", { exact: true }).click();
  await page.getByRole("checkbox", { name: "Picture without a position" }).check();
  await expect(page.getByText("1 dataset", { exact: true })).toBeVisible();
  await page.getByRole("option").first().click();
  const details = page.getByRole("region", { name: "Details" });
  await details.getByRole("button", { name: "Place it on the map…" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("The file has no coordinates");
  await dialog.getByRole("button", { name: "Draw it on the map" }).click();
  await expect(page.getByText("Drag a rectangle where")).toBeVisible();

  const canvas = page.locator(".map-canvas canvas");
  await page.waitForTimeout(900); // the map has come to rest
  const box = await canvas.boundingBox();
  if (!box) throw new Error("The map is not there");
  await page.mouse.move(box.x + box.width * 0.4, box.y + box.height * 0.3);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.6, box.y + box.height * 0.6, { steps: 5 });
  await page.mouse.up();
  await expect(page.getByText("1 dataset placed on the map.")).toBeVisible();
  await expect(details.getByText("Extent")).toBeVisible();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByText("Undone.")).toBeVisible();
  await expect(details.getByText("Extent")).toBeHidden();
  await page.getByRole("button", { name: "Hide pictures without a position" }).click();
});

test("coordinate systems are found by name and code", async ({ page, server }) => {
  await openWithData(page, server);
  await page.getByRole("option", { name: /Roads/ }).click({ modifiers: ["ControlOrMeta"] });
  await page.getByRole("toolbar").getByRole("button", { name: "Place" }).click();
  await page.getByLabel("Coordinate system").fill("portugal tm06");
  await page.getByRole("radio", { name: /Portugal TM06 EPSG:3763/ }).check();
  await page.getByRole("button", { name: "Place it" }).click();
  // Roads says itself where it is, so nothing changes.
  await expect(page.getByText("already says where it is")).toBeVisible();
});
