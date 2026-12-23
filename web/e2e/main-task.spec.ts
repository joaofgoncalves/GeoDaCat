import { join } from "node:path";
import { expect } from "@playwright/test";
import { askForFolder, check, clearOthers, test } from "./helpers";

test("add a folder, find a dataset, open its location, remove the folder", async ({
  page,
  server,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const revealed: string[] = [];
  await page.route(/^https:/, (route) => route.abort()); // works without internet
  await page.route("**/reveal", (route) => {
    revealed.push(route.request().url());
    return route.fulfill({ status: 204 });
  });

  await clearOthers(page, server);
  await page.goto("/");
  await askForFolder(page);
  await page.getByLabel("Folder", { exact: true }).fill(join(server.work, "does not exist"));
  await page.getByRole("button", { name: "Add and scan" }).click();
  await expect(page.getByRole("alert")).toContainText("not found");
  await page.getByLabel("Folder", { exact: true }).fill(server.demo);
  await page.getByRole("button", { name: "Add and scan" }).click();

  await Promise.all([
    expect(page.getByText("8 datasets")).toBeVisible(),
    expect(page.getByText("Showing the simple outline")).toBeVisible(), // goes away by itself
  ]);
  await expect(page.getByText("Up to date")).toBeVisible({ timeout: 30_000 });

  const details = page.getByRole("region", { name: "Details" });
  await page.getByRole("option", { name: /Parcels/ }).click();
  await expect(details.getByRole("heading", { name: "Parcels" })).toBeVisible();
  const preview = details.getByRole("img", { name: "Preview of Parcels" });
  await expect
    .poll(() => preview.evaluate((image: HTMLImageElement) => image.naturalWidth))
    .toBeGreaterThan(100);
  await expect(details.getByText("503", { exact: true })).toBeVisible();
  await details.getByRole("button", { name: "Trees" }).click();
  await expect(details.getByRole("heading", { name: "Trees" })).toBeVisible();

  await page.getByRole("option", { name: /Roads/ }).click();
  await expect(details.getByText("Example Town Hall")).toBeVisible();
  await details.getByRole("button", { name: "Open folder" }).click();
  await expect.poll(() => revealed.length).toBe(1);

  await page.getByRole("button", { name: "Show the folders in Câmara" }).click();
  await page.getByRole("button", { name: /^Imagery/ }).click();
  await expect(page.getByText("2 datasets")).toBeVisible();
  await page.getByRole("button", { name: /^All data/ }).click();

  await page.getByRole("button", { name: "1 file needs attention" }).click();
  await expect(page.getByRole("dialog")).toContainText("Broken_download.tif");
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "Actions for Câmara" }).click();
  await page.getByRole("menuitem", { name: "Remove…" }).click();
  await page.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(page.getByText("Where shall GeoDaCat look first?")).toBeVisible();
  await check(page, "the first page");

  // Without data of one's own there is an island to try things on.
  await page.getByRole("button", { name: /^An example/ }).click();
  await expect(page.getByText("12 datasets")).toBeVisible();
  await expect(page.getByRole("option", { name: /Terrain_10m_2023/ })).toBeVisible();
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("menuitem", { name: /^Folder/ })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: /^Example island/ })).toBeHidden();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Actions for Example island" }).click();
  await page.getByRole("menuitem", { name: "Remove…" }).click();
  await page.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(page.getByText("Where shall GeoDaCat look first?")).toBeVisible();
  expect(errors).toEqual([]);
});

test("the results work with the keyboard and in the gallery", async ({ page, server }) => {
  await page.route(/^https:/, (route) => route.abort());
  await clearOthers(page, server);
  await page.goto("/");
  await askForFolder(page);
  await page.getByLabel("Folder", { exact: true }).fill(server.demo);
  await page.keyboard.press("Enter");
  await expect(page.getByText("8 datasets")).toBeVisible();

  const list = page.getByRole("listbox");
  const selected = list.getByRole("option", { selected: true });
  await list.focus();
  await page.keyboard.press("ArrowDown");
  await expect(selected).toContainText("DTM_25m_2021");
  await page.keyboard.press("End");
  await expect(selected).toContainText("Weather_stations");
  await page.keyboard.press("ArrowUp");
  await expect(selected).toContainText("Trees");

  await page.getByRole("button", { name: "Gallery" }).click();
  await list.focus();
  await page.keyboard.press("Home");
  await page.keyboard.press("ArrowRight");
  await expect(selected).toContainText("Land_cover_2018");

  await page.getByRole("combobox", { name: /Search names/ }).fill("CAMARA satellite");
  await expect(page.getByText("1 dataset", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /^Raster/ }).click();
  await page.getByRole("combobox", { name: /Search names/ }).fill("nothing like this");
  await page.getByRole("button", { name: "Show everything" }).click();
  await expect(page.getByText("8 datasets")).toBeVisible();
});
