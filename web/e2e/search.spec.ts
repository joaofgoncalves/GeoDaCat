import { resolve } from "node:path";
import { expect, type Page, test } from "@playwright/test";

const FOLDER = resolve("../build/e2e/Câmara");

test.beforeEach(async ({ page }) => {
  await page.route(/^https:/, (route) => route.abort()); // works without internet
  await page.goto("/");
  const welcome = page.getByText("Add a folder to begin");
  await expect(welcome.or(page.getByText("8 datasets"))).toBeVisible();
  if (await welcome.isVisible()) {
    await page.getByRole("button", { name: "Add folder" }).click();
    await page.getByLabel("Folder", { exact: true }).fill(FOLDER);
    await page.keyboard.press("Enter");
  }
  await expect(page.getByText("Up to date")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("8 datasets")).toBeVisible();
});

const searchBox = (page: Page) => page.getByRole("combobox", { name: /Search names/ });
const count = (page: Page, text: string) =>
  expect(page.getByText(text, { exact: true })).toBeVisible();

/** Positions on the map as parts of its width and height. */
async function onMap(page: Page) {
  const canvas = page.locator(".map-canvas canvas");
  await expect(canvas).toBeVisible();
  await page.waitForTimeout(900); // the map has come to rest
  const box = await canvas.boundingBox();
  if (!box) throw new Error("The map is not there");
  return (x: number, y: number): [number, number] => [
    box.x + x * box.width,
    box.y + y * box.height,
  ];
}

async function drag(page: Page, from: [number, number], to: [number, number]) {
  await page.mouse.move(...from);
  await page.mouse.down();
  await page.mouse.move((from[0] + to[0]) / 2, (from[1] + to[1]) / 2);
  await page.mouse.move(...to);
  await page.mouse.up();
}

test("filters narrow the results, show in the address, and Back undoes them", async ({ page }) => {
  const chips = page.getByRole("list", { name: "Active filters" });
  await page.getByRole("button", { name: /^2023: 2/ }).click();
  await count(page, "2 datasets");
  await page.getByRole("checkbox", { name: /Imagery/ }).check();
  await expect(chips).toContainText("Imagery");
  expect(page.url()).toContain("theme=Imagery");
  await page.goBack();
  await expect(chips).not.toContainText("Imagery");
  await expect(chips).toContainText("2023");
  await page.reload();
  await count(page, "2 datasets");
  await page.getByRole("button", { name: "Remove the filter 2023" }).click();
  await count(page, "8 datasets");
});

test("plots are hidden until they are wanted", async ({ page }) => {
  await expect(page.getByText("1 picture without a position is hidden")).toBeVisible();
  await page.getByRole("button", { name: "Show", exact: true }).click();
  await count(page, "9 datasets");
  await page.getByRole("option", { name: /Residuals_plot/ }).click();
  await expect(page.getByText("An image without a position")).toBeVisible();
  await page.reload();
  await count(page, "9 datasets"); // the choice is remembered
  await page.getByRole("button", { name: "Hide pictures without a position" }).click();
  await count(page, "8 datasets");
});

test("areas drawn on the map find what lies there", async ({ page }) => {
  let at = await onMap(page);
  await page.getByRole("button", { name: "Search in a rectangle" }).click();
  await drag(page, at(0.45, 0.4), at(0.55, 0.6));
  const chips = page.getByRole("list", { name: "Active filters" });
  await expect(chips).toContainText("Rectangle");
  await expect(page.getByLabel("Sort by")).toHaveValue("best");
  await page.getByLabel("Show data that").selectOption("within");
  await count(page, "0 datasets");
  await page.getByRole("button", { name: "Remove the search area" }).click();
  await count(page, "8 datasets");

  at = await onMap(page);
  await page.getByRole("button", { name: "Search in a polygon" }).click();
  await page.mouse.click(...at(0.15, 0.1));
  await page.mouse.click(...at(0.2, 0.1));
  await page.mouse.dblclick(...at(0.17, 0.3));
  await expect(chips).toContainText("Polygon");
  await count(page, "0 datasets"); // nothing lies in this corner
  await page.getByRole("button", { name: "Show everything" }).click();

  at = await onMap(page);
  await page.getByRole("button", { name: "Search around a point" }).click();
  await page.keyboard.press("Escape");
  await count(page, "8 datasets");
  await page.getByRole("button", { name: "Search around a point" }).click();
  await drag(page, at(0.5, 0.5), at(0.52, 0.5));
  await expect(chips).toContainText("around a point");
});

test("a word and a place, and the view of the map", async ({ page }) => {
  await searchBox(page).fill("roads lisb");
  await page.getByRole("option", { name: /Lisbon.*Portugal/ }).click();
  await expect(page.getByRole("list", { name: "Active filters" })).toContainText(
    "10 km around Lisbon",
  );
  await count(page, "1 dataset");
  await page.getByLabel("Radius").selectOption("1000");
  await expect(page.getByRole("list", { name: "Active filters" })).toContainText(
    "1 km around Lisbon",
  );
  await page.getByRole("button", { name: "Clear all" }).click();
  await count(page, "8 datasets");

  await searchBox(page).fill("tokyo");
  await page
    .getByRole("option", { name: /Tokyo.*Japan/ })
    .first()
    .click();
  await count(page, "0 datasets");
  await page.waitForTimeout(900);
  await page.getByRole("button", { name: "Search only what the map shows" }).click();
  await count(page, "0 datasets");
  await page.getByRole("button", { name: "Show all results" }).isDisabled();
  await page.getByRole("button", { name: "Search only what the map shows" }).click();
  await count(page, "8 datasets");
});

test("overlapping data and the larger preview", async ({ page }) => {
  await page.getByRole("option", { name: /Parcels/ }).click();
  const details = page.getByRole("region", { name: "Details" });
  await details.getByTitle("Open a larger preview").click();
  const large = page.getByRole("dialog").getByRole("img", { name: "Preview of Parcels" });
  await expect
    .poll(() => large.evaluate((image: HTMLImageElement) => image.naturalWidth), {
      timeout: 20_000,
    })
    .toBeGreaterThan(1500);
  await page.keyboard.press("Escape");
  await details.getByRole("button", { name: "Find overlapping data" }).click();
  await expect(page.getByRole("list", { name: "Active filters" })).toContainText(
    "Overlaps Parcels",
  );
  await count(page, "7 datasets");
});
