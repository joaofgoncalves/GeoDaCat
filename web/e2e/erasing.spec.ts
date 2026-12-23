import { expect, type Page } from "@playwright/test";
import { check, openSettings, openWithData, test } from "./helpers";

const PAGE = "Erase the catalogue";
const ask = async (page: Page) => {
  await openSettings(page, PAGE);
  await page.getByRole("button", { name: "Erase the catalogue…" }).click();
  return page.getByRole("dialog", { name: "Erase the whole catalogue?" });
};

test("the whole catalogue is erased only after a clear yes, and a backup brings it back", async ({
  page,
  context,
  server,
}) => {
  await openWithData(page, server);
  await page
    .getByRole("listbox", { name: "Datasets" })
    .getByRole("option")
    .filter({ hasText: "Roads" })
    .first()
    .click();
  await page.getByRole("combobox", { name: "Add a tag" }).fill("precious");
  await page.keyboard.press("Enter");
  await expect(page.getByText("“precious” put on 1 dataset.")).toBeVisible();
  const other = await context.newPage(); // somebody who looks at the same catalogue
  await other.route(/^https:/, (route) => route.abort());
  await other.goto("/");
  await expect(other.getByText("8 datasets")).toBeVisible();

  await openSettings(page, PAGE);
  await expect(page.getByText("Be careful: this cannot be undone")).toBeVisible();
  await expect(page.getByText("Your data files. GeoDaCat never changes")).toBeVisible();
  await check(page, "the page about erasing");
  await page.keyboard.press("Escape");

  // A half answer does nothing, neither with the mouse nor with the keyboard.
  let dialog = await ask(page);
  const go = dialog.getByRole("button", { name: "Erase the catalogue", exact: true });
  const word = dialog.getByLabel("Type “erase” to confirm");
  await expect(dialog.getByRole("definition").nth(1)).toHaveText("8");
  await expect(go).toBeDisabled();
  await word.fill("eras");
  await word.press("Enter");
  await expect(go).toBeDisabled();
  await word.fill("Erase ");
  await expect(go).toBeEnabled();
  await check(page, "the question before erasing");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByText("8 datasets")).toBeVisible();

  dialog = await ask(page);
  await expect(dialog.getByRole("radio", { name: /^Make a backup first/ })).toBeChecked();
  await word.fill("erase");
  await expect(go).toBeEnabled(); // once it has counted what is there
  await word.press("Enter");
  await expect(page.getByText("The catalogue is empty now.")).toBeVisible();
  await expect(page.getByText("Where shall GeoDaCat look first?")).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(other.getByText("Where shall GeoDaCat look first?")).toBeVisible();
  await other.close();

  await openSettings(page, "Backups");
  const copy = page.getByRole("listitem").filter({ hasText: "Before erasing the catalogue" });
  await copy.getByRole("button", { name: "Restore…" }).click();
  await page.getByRole("button", { name: "Go back to it" }).click();
  await expect(page.getByText("8 datasets")).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "precious" })).toBeVisible();

  dialog = await ask(page);
  await dialog.getByRole("radio", { name: /^Delete all backups as well/ }).check();
  await expect(dialog).toContainText("Nothing can bring the catalogue back after this.");
  await word.fill("erase");
  await go.click();
  await expect(page.getByText("Where shall GeoDaCat look first?")).toBeVisible();
  await openSettings(page, "Backups");
  await expect(page.getByText("There are no backups yet.")).toBeVisible();
});

test("other computers cannot erase the catalogue", async ({ page, server }) => {
  await openWithData(page, server);
  await page.request.patch("/api/network", { data: { on: true } });
  try {
    await page.goto(server.url.replace("127.0.0.1", "127.0.0.2"));
    await expect(page.getByText("8 datasets")).toBeVisible();
    await openSettings(page, "Appearance");
    const pages = page.getByRole("navigation", { name: "Parts of the settings" });
    await expect(pages.getByRole("button", { name: "Themes" })).toBeVisible();
    await expect(pages.getByRole("button", { name: PAGE })).toHaveCount(0);
  } finally {
    await page.request.patch(`${server.url}/api/network`, { data: { on: false } });
  }
});
