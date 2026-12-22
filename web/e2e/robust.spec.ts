import { expect, type Page } from "@playwright/test";
import { openWithData, test } from "./helpers";

const searchBox = (page: Page) => page.getByRole("combobox", { name: /Search names/ });
const count = (page: Page, text: string) =>
  expect(page.getByText(text, { exact: true })).toBeVisible();
const bar = (page: Page) => page.getByRole("toolbar", { name: "Selected datasets" });

test("only what is in sight is picked, and everything but a few can be", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  await count(page, "8 datasets");
  const rows = page.locator(".table-row");
  await rows.filter({ hasText: "Roads" }).click();
  await searchBox(page).fill("Parcels");
  await expect(rows).toHaveCount(1);
  await rows.first().locator(".pick").click();
  await expect(bar(page)).toContainText("1 selected");

  // The first Escape closes the suggestions, the second empties the field.
  await searchBox(page).click();
  await expect(page.locator(".suggestions")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator(".suggestions")).toBeHidden();
  await expect(searchBox(page)).toHaveValue("Parcels");
  await page.keyboard.press("Escape");
  await count(page, "8 datasets");

  await rows.nth(1).click();
  await page.keyboard.press("Control+a");
  await expect(bar(page)).toContainText("8 selected");
  await rows.nth(2).locator(".pick").click();
  await expect(bar(page)).toContainText("7 selected");
});

test("a visit to the maps keeps the search, also with Back and Forward", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  await searchBox(page).fill("rios");
  await expect(page).toHaveURL(/q=rios/);
  const maps = page.getByRole("button", { name: "Maps", exact: true });
  await maps.click();
  await expect(page).toHaveURL(/#maps/);
  await page.goBack();
  await page.goForward();
  await expect(page).toHaveURL(/#maps/);
  await page.getByRole("button", { name: "Data", exact: true }).click();
  await expect(searchBox(page)).toHaveValue("rios");
});

test("a part that fails does not empty the window", async ({ page, server }) => {
  await page.addInitScript(() => {
    const before = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, ...given: [never]) {
      return String(given[0]).startsWith("webgl") ? null : before.apply(this, given);
    } as typeof before;
  });
  await openWithData(page, server);
  await expect(page.getByText("The map cannot be shown here.")).toBeVisible();
  await count(page, "8 datasets");
  await page.getByRole("option").first().click();

  await page.route(/assets.*Composer/, (route) => route.abort());
  await page.getByRole("button", { name: "Maps", exact: true }).click();
  await expect(page.getByText("The maps could not be opened.")).toBeVisible();
  await page.unroute(/assets.*Composer/);
  await page.getByRole("button", { name: "Reload" }).click();
  await expect(page.getByRole("heading", { name: "Maps", exact: true })).toBeVisible();
});

test("results come back by themselves after a lost connection", async ({ page, server }) => {
  await openWithData(page, server);
  await page.route("**/api/**", (route) => route.abort());
  await searchBox(page).fill("rios");
  await expect(page.getByText("GeoDaCat did not answer.").first()).toBeVisible();
  await expect(page.getByText("No connection to GeoDaCat.")).toBeVisible({ timeout: 15_000 });
  await page.unroute("**/api/**");
  await expect(page.getByRole("option").first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("GeoDaCat did not answer.")).toHaveCount(0);
});
