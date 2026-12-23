import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, type Page } from "@playwright/test";
import { addFolder, check, chooseLook, openWithData, test } from "./helpers";

const NAMES = [
  "roads_2005-03-14",
  "roads_2005-03-22",
  "parcels_2005-04-02",
  "cover_2001-2010",
  "census_2005",
  "rain_2019-07",
];

test.beforeEach(async ({ page, server }) => {
  const folder = resolve(server.work, "Dated");
  mkdirSync(folder, { recursive: true });
  const point = {
    type: "Feature",
    properties: {},
    geometry: { type: "Point", coordinates: [0, 0] },
  };
  for (const name of NAMES) {
    const content = { type: "FeatureCollection", features: [point] };
    writeFileSync(resolve(folder, `${name}.geojson`), JSON.stringify(content));
  }
  await openWithData(page, server);
  await addFolder(page, folder);
  await expect(page.getByText("14 datasets")).toBeVisible({ timeout: 30_000 });
});

const field = (page: Page, name: "From" | "To") => page.getByLabel(name, { exact: true });
const chips = (page: Page) => page.locator(".active-filters");
const row = (page: Page, name: string) => page.getByRole("option", { name: new RegExp(name) });

async function typeDate(page: Page, name: "From" | "To", text: string) {
  await field(page, name).fill(text);
  await field(page, name).press("Enter");
}

test("dates are typed as people write them", async ({ page }) => {
  await typeDate(page, "From", "1.3.2005");
  await typeDate(page, "To", "03/2005");
  await expect(field(page, "From")).toHaveValue("01/03/2005");
  await expect(field(page, "To")).toHaveValue("31/03/2005");
  await typeDate(page, "From", "2005-03"); // the same day in another form
  await expect(field(page, "From")).toHaveValue("01/03/2005");
  await expect(chips(page)).toContainText("1 Mar 2005 to 31 Mar 2005");
  await expect(page.getByText("3 datasets")).toBeVisible(); // two days, and the period around them

  // What is known only by its year stays out, and says so.
  await expect(page.getByText("1 more is known only by its month or year.")).toBeVisible();
  await page.getByRole("button", { name: "Include" }).click();
  await expect(page.getByText("4 datasets")).toBeVisible();
  await page.reload();
  await expect(page.getByText("4 datasets")).toBeVisible();
  await page.getByRole("button", { name: "Leave out", exact: true }).click();

  await typeDate(page, "To", "31/02/2005");
  await expect(page.getByRole("alert")).toContainText("Write a date such as 14/03/2005");
  await expect(page.getByText("3 datasets")).toBeVisible(); // as before
  await typeDate(page, "To", "1999"); // before the beginning, which gives way
  await expect(field(page, "From")).toHaveValue("");
  await expect(chips(page)).toContainText("until 1999");
});

test("a day is picked from the calendar, also by keyboard", async ({ page }) => {
  await page.getByRole("button", { name: /^2005: / }).click();
  await page.getByRole("button", { name: /^Mar 2005: / }).click();
  await expect(page.getByText("3 datasets")).toBeVisible();
  await page.getByRole("button", { name: "Pick a day: From" }).click();
  const calendar = page.getByRole("dialog", { name: "Pick a day: From" });
  await expect(
    calendar.getByRole("button", { name: "14 March 2005, Monday, has data" }),
  ).toBeVisible();
  await expect(calendar.getByRole("button", { name: "15 March 2005, Tuesday" })).toBeVisible();
  await check(page, "the calendar");
  await expect(calendar.getByRole("button", { name: /^1 March/ })).toBeFocused();
  await page.keyboard.press("PageDown");
  await expect(calendar.getByRole("button", { name: /^1 April/ })).toBeFocused();
  await page.keyboard.press("PageUp");
  for (const key of ["ArrowDown", "ArrowDown", "ArrowDown"]) await page.keyboard.press(key);
  await expect(
    calendar.getByRole("button", { name: "22 March 2005, Tuesday, has data" }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(calendar).toBeHidden();
  await expect(field(page, "From")).toHaveValue("22/03/2005");
  await expect(page.getByText("2 datasets")).toBeVisible();

  await page.getByRole("button", { name: "Pick a day: To" }).click();
  await page.getByRole("combobox", { name: "Month" }).selectOption("April");
  await page.getByRole("button", { name: "Whole month" }).click();
  await expect(chips(page)).toContainText("1 Apr 2005 to 30 Apr 2005");
});

test("files are found by the day of their last change", async ({ page }) => {
  await page.getByRole("button", { name: "File changed" }).click();
  await page.getByRole("button", { name: "Pick a day: From" }).click();
  await page.getByRole("button", { name: "Today", exact: true }).click();
  await expect(chips(page)).toContainText("Changed: since");
  await expect(row(page, "census_2005")).toBeVisible();
  await chooseLook(page, "Dark");
  await check(page, "the filter of dates in the dark");
  await chooseLook(page, "As this computer");
});

test("a date is corrected to the day", async ({ page }) => {
  await row(page, "census_2005").click();
  const details = page.getByRole("region", { name: "Details" });
  await expect(details.getByText("2005, from its name")).toBeVisible();
  await details.getByRole("button", { name: "Edit", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: /^Describe/ });
  await dialog.getByLabel("Date", { exact: true }).fill("14/3/2005");
  await check(page, "the window for editing");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(details.getByText("14 Mar 2005, by you")).toBeVisible();
  await typeDate(page, "From", "14/03/2005");
  await typeDate(page, "To", "14/03/2005");
  await expect(page.getByText("3 datasets")).toBeVisible();

  await details.getByRole("button", { name: "Edit", exact: true }).click();
  await dialog.getByRole("button", { name: "It has no date" }).click();
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("2 datasets")).toBeVisible();
  await page.getByRole("button", { name: "Undo" }).first().click();
  await expect(page.getByText("3 datasets")).toBeVisible();
});

test("a wrong date is not saved", async ({ page }) => {
  await row(page, "rain_2019-07").click();
  const details = page.getByRole("region", { name: "Details" });
  await details.getByRole("button", { name: "Edit", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: /^Describe/ });
  await dialog.getByLabel("Title").fill("Rain in July");
  await dialog.getByLabel("Date", { exact: true }).fill("31/02/2019");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Write a date such as");
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Date", { exact: true }).fill("2019-07-05"); // the other way is fine too
  await dialog.getByLabel("Date", { exact: true }).press("Enter");
  await expect(details.getByText("5 Jul 2019, by you")).toBeVisible();
});
