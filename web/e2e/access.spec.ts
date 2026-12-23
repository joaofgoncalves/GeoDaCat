import { expect } from "@playwright/test";
import { check, chooseLook, openSettings, openWithData, test } from "./helpers";

test("every main view can be used by everyone", async ({ page, server }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openWithData(page, server);
  await check(page, "the list");
  await page.getByRole("option", { name: /Parcels/ }).click();
  await expect(page.getByRole("button", { name: "Open folder" }).first()).toBeVisible();
  await check(page, "the details");
  await page.getByRole("button", { name: "Gallery" }).click();
  await check(page, "the gallery");
  await page.getByRole("button", { name: "Table", exact: true }).click();
  await page.getByRole("button", { name: "Open table" }).click();
  await expect(page.getByRole("tab", { name: "Parcels" })).toBeVisible();
  await check(page, "the attribute table");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("menuitem", { name: /^Web service/ })).toBeVisible();
  await page.keyboard.press("Escape");
  for (const part of [
    "Appearance",
    "Themes",
    "Indexing",
    "Backups",
    "Other computers",
    "QGIS and others",
    "Erase the catalogue",
  ]) {
    await openSettings(page, part);
    await check(page, `the settings: ${part}`);
    await page.keyboard.press("Escape");
  }
  for (const entry of ["Recent changes…", "About GeoDaCat", "User guide"]) {
    await page.getByRole("button", { name: "Menu", exact: true }).click();
    await page.getByRole("menuitem", { name: entry }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await check(page, entry);
    await page.keyboard.press("Escape");
  }
});

test("the dark look and the overview are as easy to read", async ({ page, server }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openWithData(page, server);
  await chooseLook(page, "Dark");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("option", { name: /Parcels/ }).click();
  await expect(page.getByRole("button", { name: "Open folder" }).first()).toBeVisible();
  await check(page, "the dark list");
  await openSettings(page, "Erase the catalogue");
  await page.getByRole("button", { name: "Erase the catalogue…" }).click();
  await expect(page.getByRole("dialog").getByText("This will be gone:")).toBeVisible();
  await check(page, "the dark question before erasing");
  await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", { name: "Overview" }).click();
  const overview = page.getByRole("region", { name: "Overview" });
  await expect(overview.getByRole("button", { name: /^Vector/ })).toContainText("4");
  await check(page, "the dark overview");
  await page.reload(); // the choice is kept
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await chooseLook(page, "Light");
  await page.getByRole("button", { name: "Overview" }).click();
  await check(page, "the light overview");

  // A bar is a filter, and the numbers follow.
  await overview.getByRole("button", { name: /^Vector/ }).click();
  await expect(page.getByText("4 datasets")).toBeVisible();
  await expect(overview.getByRole("definition").first()).toHaveText("4");
});

test("the tab and About say what GeoDaCat is, and who made it", async ({ page, server }) => {
  await openWithData(page, server);
  await expect(page).toHaveTitle("GeoDaCat – Geospatial Data Catalogue");
  await expect(page.locator("link[rel=icon]")).toHaveAttribute("href", "/icon-small.svg");
  await page.getByRole("button", { name: "Menu", exact: true }).click();
  await page.getByRole("menuitem", { name: "About GeoDaCat" }).click();
  const about = page.getByRole("dialog", { name: "About GeoDaCat" });
  await expect(about.getByText("Geospatial Data Catalogue")).toBeVisible();
  await expect(about.getByText("Anthropic Claude Code and OpenAI Codex")).toBeVisible();
  await expect(about.getByRole("heading", { name: "AI declaration" })).toBeVisible();
  await about.getByText("How this was estimated").click();
  await expect(about.getByRole("link", { name: "aidecl.org" })).toBeVisible();
  await check(page, "the About window");
});

test("the guide opens with F1 and finds words", async ({ page, server }) => {
  await openWithData(page, server);
  await page.keyboard.press("F1");
  const guide = page.getByRole("dialog", { name: "User guide" });
  await expect(guide.getByRole("heading", { name: "First steps" })).toBeVisible();
  await guide.getByRole("searchbox").fill("password");
  await guide.getByRole("button", { name: "PostGIS databases" }).click();
  await expect(guide.getByText("encrypted for your account")).toBeVisible();

  // Links turn the pages of the guide, and leave the window behind it alone.
  await guide.getByRole("searchbox").fill("");
  await guide.getByRole("button", { name: "The map", exact: true }).click();
  const address = page.url();
  await guide.getByRole("link", { name: "web services" }).first().click();
  await expect(guide.getByRole("heading", { name: "Web services" })).toBeVisible();
  expect(page.url()).toBe(address);
});

test("a window from before an update offers the new version", async ({ page, server }) => {
  await page.route("**/api/health", async (route) => {
    const answer = await (await route.fetch()).json();
    await route.fulfill({ json: { ...answer, version: "99.0.0" } });
  });
  await openWithData(page, server);
  await expect(page.getByText("GeoDaCat was updated to version 99.0.0.")).toBeVisible();
  await page.getByRole("button", { name: "Show the new version" }).click();
  // Asked once. If the page is still the same, saying it again would not help.
  await expect(page.getByText("8 datasets")).toBeVisible();
  await expect(page.getByText("GeoDaCat was updated")).toBeHidden();
});
