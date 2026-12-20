import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";
import { openWithData, test } from "./helpers";

/** Contrast, names of controls, roles, headings: what a program can check by itself. */
async function check(page: Page, where: string) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"])
    .exclude(".maplibregl-canvas-container") // drawn, and described beside it
    .analyze();
  const found = violations.map(
    (one) =>
      `${one.id}: ${one.help}\n   ${one.nodes.map((node) => node.html.slice(0, 160)).join("\n   ")}`,
  );
  expect(found.join("\n"), where).toBe("");
}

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
  for (const entry of ["Backups…", "Recent changes…", "About GeoDaCat", "User guide"]) {
    await page.getByRole("button", { name: "More", exact: true }).click();
    await page.getByRole("menuitem", { name: entry }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await check(page, entry);
    await page.keyboard.press("Escape");
  }
});

test("the guide opens with F1 and finds words", async ({ page, server }) => {
  await openWithData(page, server);
  await page.keyboard.press("F1");
  const guide = page.getByRole("dialog", { name: "User guide" });
  await expect(guide.getByRole("heading", { name: "First steps" })).toBeVisible();
  await guide.getByRole("searchbox").fill("password");
  await guide.getByRole("button", { name: "PostGIS databases" }).click();
  await expect(guide.getByText("encrypted for your account")).toBeVisible();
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
