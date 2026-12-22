import { resolve } from "node:path";
import { expect } from "@playwright/test";
import { addFolder, openWithData, test } from "./helpers";

test("satellite scenes by date, clouds and mission", async ({ page, server }) => {
  await openWithData(page, server);
  await addFolder(page, resolve(server.work, "Satellite"));
  await expect(page.getByText("13 datasets")).toBeVisible();
  await expect(page.getByText("Up to date")).toBeVisible({ timeout: 30_000 });

  await page.getByRole("button", { name: /^2023: / }).click();
  await page.getByRole("button", { name: "Jul 2023: 3" }).click(); // with Satellite_scene_20230714
  await expect(page.getByText("3 datasets")).toBeVisible();
  await page.getByRole("checkbox", { name: /Sentinel-2/ }).check();
  await expect(page.getByText("1 dataset", { exact: true })).toBeVisible();

  await page.getByRole("option", { name: /S2B_MSIL2A/ }).click();
  const details = page.getByRole("region", { name: "Details" });
  await expect(details.getByText("14 Jul 2023, 11:21 UTC")).toBeVisible();
  await expect(details.getByText("34.5%")).toBeVisible();
  await expect(details.getByText("37, descending")).toBeVisible();

  // The address carries the dates, so a reload finds the same.
  await page.reload();
  await expect(page.getByText("1 dataset", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Clear all" }).click();
  await page.locator(".table-head").getByRole("button", { name: "Date" }).click();
  await expect(page.getByRole("option").first()).toContainText("S2A_MSIL2A_20230818");
});
