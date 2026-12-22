import { expect } from "@playwright/test";
import { check, openWithData, test } from "./helpers";

test("a file that can never be read can be dismissed, and brought back", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  await page.getByRole("button", { name: "1 file needs attention" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading", { name: "Could not be read" })).toBeVisible();
  await dialog.getByRole("button", { name: /^Dismiss / }).click();
  await expect(dialog.getByText("Nothing needs attention.")).toBeVisible();
  await dialog.getByText("Dismissed (1)").click();
  await check(page, "dismissed files");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "1 file needs attention" })).toBeHidden();

  await page
    .getByRole("button", { name: /^Actions for/ })
    .first()
    .click();
  await page.getByRole("menuitem", { name: "Files that need attention…" }).click();
  await dialog.getByRole("button", { name: /^Bring back / }).click();
  await expect(dialog.getByRole("heading", { name: "Could not be read" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "1 file needs attention" })).toBeVisible();
});
