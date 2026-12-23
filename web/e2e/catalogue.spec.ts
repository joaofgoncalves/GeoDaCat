import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { expect, type Page } from "@playwright/test";
import { check, openSettings, openWithData, test } from "./helpers";

const PAGE = "Catalogue";
const settings = (page: Page) => page.getByRole("region", { name: PAGE, exact: true });

test("the catalogue is measured, checked, and moved to another folder and back", async ({
  page,
  server,
}) => {
  const usual = resolve(server.work, "catalogue");
  const target = resolve(server.work, "Large drive", "Catálogo");
  let shown = 0;
  // The file manager of whoever runs the tests stays closed.
  await page.route("**/api/catalogue/place/show", (route) => {
    shown += 1;
    return route.fulfill({ status: 204 });
  });
  await openWithData(page, server);
  await openSettings(page, PAGE);
  const inside = settings(page);
  await expect(inside.getByText(usual, { exact: true })).toBeVisible();
  await expect(inside.getByText(/^This is the usual folder\. On .* free\.$/)).toBeVisible();
  await expect(inside.getByRole("term").filter({ hasText: "Together" })).toBeVisible();
  await expect(inside.getByRole("definition").first()).toHaveText(/\d+(\.\d+)? [KM]B/);
  await inside.getByRole("button", { name: /^Open in/ }).click();
  await expect.poll(() => shown).toBe(1);
  await inside.getByRole("button", { name: "Check the catalogue" }).click();
  await expect(inside.getByText("No faults were found.")).toBeVisible();
  await check(page, "the page about the catalogue");

  // A folder that is not suitable: nothing happens, and the reason is said.
  await inside.getByRole("button", { name: "Move the catalogue…" }).click();
  const dialog = page.getByRole("dialog", { name: "Move the catalogue" });
  const field = dialog.getByLabel("New folder");
  const next = dialog.getByRole("button", { name: "Continue" });
  await expect(next).toBeDisabled();
  await field.fill(resolve(server.demo, "GeoDaCat"));
  await next.click();
  await expect(dialog.getByRole("alert")).toContainText("GeoDaCat never writes into folders");
  await check(page, "a folder that is not suitable");

  await field.fill(target);
  await expect(dialog.getByRole("alert")).toHaveCount(0);
  await next.click();
  await expect(dialog.getByText("The folder will be made.")).toBeVisible();
  await expect(dialog.getByText(/checks the copy, and only then deletes/)).toBeVisible();
  const go = dialog.getByRole("button", { name: "Move the catalogue" });
  await expect(go).toBeDisabled();
  await dialog.getByRole("checkbox", { name: "I have read this" }).check();
  await check(page, "the last question before moving");
  await go.click();
  await expect(page.getByText(`The catalogue lies in ${target} now.`)).toBeVisible();
  await expect(inside.getByText(target, { exact: true })).toBeVisible();
  await expect(inside.getByText(`The usual folder is ${usual}.`, { exact: false })).toBeVisible();
  expect(existsSync(resolve(target, "catalogue.sqlite"))).toBe(true);
  expect(existsSync(resolve(usual, "catalogue.sqlite"))).toBe(false);
  await page.keyboard.press("Escape");
  await expect(page.getByText("8 datasets")).toBeVisible();
  await page.reload();
  await expect(page.getByText("8 datasets")).toBeVisible();

  await openSettings(page, PAGE);
  await inside.getByRole("button", { name: "Back to the usual folder…" }).click();
  const back = page.getByRole("dialog", { name: "Move the catalogue back to the usual folder" });
  // This time the page hears of the move only when it is over, as on a slow connection.
  await page.route("**/api/catalogue/place/move", async (route) => {
    const answer = await route.fetch();
    const isOver = async () => {
      const now = await (await page.request.get("/api/catalogue/place")).json();
      return now.move.is_over;
    };
    await expect.poll(isOver).toBe(true);
    await route.fulfill({ response: answer });
  });
  await back.getByRole("button", { name: "Move the catalogue" }).click();
  await expect(page.getByText(`The catalogue lies in ${usual} now.`)).toBeVisible();
  await expect(inside.getByText(/^This is the usual folder\./)).toBeVisible();
  expect(existsSync(resolve(target, "catalogue.sqlite"))).toBe(false);
  await page.keyboard.press("Escape");
  await expect(page.getByText("8 datasets")).toBeVisible();
});

test("a drive that is away is said, and the page comes back by itself", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  const real = await (await page.request.get("/api/catalogue/place")).json();
  let isAway = true;
  await page.route("**/api/catalogue/place", (route) =>
    route.fulfill({
      json: isAway
        ? {
            ...real,
            folder: "E:\\GeoDaCat",
            is_usual: false,
            is_away: true,
            problem: "The catalogue lies in E:\\GeoDaCat, which cannot be reached at the moment.",
          }
        : { ...real, folder: "E:\\GeoDaCat", is_usual: false },
    }),
  );
  await page.reload();
  await expect(page.getByRole("alert")).toContainText("E:\\GeoDaCat, which cannot be reached");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Begin with an empty catalogue" })).toBeVisible();
  await check(page, "the page without the catalogue");

  await page.getByRole("button", { name: "It is somewhere else now…" }).click();
  const dialog = page.getByRole("dialog", { name: "Where is the catalogue now?" });
  await dialog.getByLabel("New folder").fill(server.demo);
  await dialog.getByRole("button", { name: "Continue" }).click();
  await expect(dialog.getByRole("alert")).toBeVisible();
  await page.keyboard.press("Escape");

  isAway = false;
  await expect(page.getByText("8 datasets")).toBeVisible();
});

test("other computers learn nothing about the place of the catalogue", async ({ page, server }) => {
  await openWithData(page, server);
  await page.request.patch("/api/network", { data: { on: true } });
  try {
    await page.goto(server.url.replace("127.0.0.1", "127.0.0.2"));
    await expect(page.getByText("8 datasets")).toBeVisible();
    await openSettings(page, "Appearance");
    const pages = page.getByRole("navigation", { name: "Parts of the settings" });
    await expect(pages.getByRole("button", { name: "Themes" })).toBeVisible();
    await expect(pages.getByRole("button", { name: PAGE, exact: true })).toHaveCount(0);
  } finally {
    await page.goto(server.url);
    await page.request.patch("/api/network", { data: { on: false } });
  }
});
