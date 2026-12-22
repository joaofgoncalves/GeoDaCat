import { expect, type Page } from "@playwright/test";
import { check, openWithData, test } from "./helpers";

const saved = (page: Page) => page.getByRole("status").filter({ hasText: /^Saved$/ });
const title = (page: Page) =>
  page.getByRole("region", { name: /^Page of/ }).getByRole("button", { name: "Title" });

/** Makes a map of the parcels and says where it is saved. */
async function makeMap(page: Page) {
  await page.getByRole("option", { name: /Parcels/ }).click();
  await page.getByRole("button", { name: "Make a map" }).click();
  await expect(title(page)).toBeVisible({ timeout: 30_000 });
  const maps = (await (await page.request.get("/api/maps")).json()) as { uid: string }[];
  return `/api/maps/${maps[0]?.uid}`;
}

async function writeTitle(page: Page, text: string) {
  await title(page).click();
  await page.getByLabel("Text", { exact: true }).fill(text);
}

test("nothing done in a map is lost", async ({ page, context, server }) => {
  await openWithData(page, server);
  const map = await makeMap(page);

  // The server cannot save for a while.
  await page.route(`**${map}`, (route) =>
    route.request().method() === "PUT" ? route.fulfill({ status: 500 }) : route.continue(),
  );
  await writeTitle(page, "Kept in spite of a fault");
  await expect(page.getByText("The map is not saved yet.")).toBeVisible();
  await expect(page.getByLabel("Text", { exact: true })).toHaveValue("Kept in spite of a fault");
  await expect(page.getByTitle("Undo (Ctrl+Z)")).toBeEnabled();
  await page.unroute(`**${map}`);
  await expect(saved(page)).toBeVisible({ timeout: 10_000 });

  // Closed a moment after the change.
  await writeTitle(page, "Written just before");
  await page.reload();
  await expect(title(page)).toBeVisible({ timeout: 30_000 });
  await title(page).click();
  await expect(page.getByLabel("Text", { exact: true })).toHaveValue("Written just before");

  // Two windows change different things.
  const other = await context.newPage();
  await other.route(/^https:/, (route) => route.abort());
  await other.goto(page.url());
  await expect(title(other)).toBeVisible({ timeout: 30_000 });
  await writeTitle(other, "From the other window");
  await expect(saved(other)).toBeVisible();
  await page
    .getByRole("button", { name: "Hide Parcels" })
    .or(page.getByLabel("Show Parcels"))
    .click();
  await expect(saved(page)).toBeVisible();
  await expect
    .poll(async () => {
      const { document } = await (await page.request.get(map)).json();
      return [
        document.elements.find((one: { kind: string }) => one.kind === "title").text,
        document.layers[0].visible,
      ];
    })
    .toEqual(["From the other window", false]);
  await other.close();
});

test("a page size is taken when it is complete, and Ctrl+Z works beside a list", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  const map = await makeMap(page);
  await page.getByRole("button", { name: "Page", exact: true }).click();
  const size = page.getByRole("combobox", { name: "Size" });
  const before = await size.inputValue();
  await size.selectOption("");
  const width = page.getByLabel("Width (mm)");
  await width.fill("12");
  await expect(page.getByTitle("Undo (Ctrl+Z)")).toBeDisabled();
  await width.fill("120");
  await width.press("Enter");
  await expect(saved(page)).toBeVisible();
  await expect
    .poll(async () => (await (await page.request.get(map)).json()).document.page.width)
    .toBe(120);
  await size.focus();
  await page.keyboard.press("Control+z");
  await expect(width).not.toHaveValue("120");
  await expect(page.getByTitle("Undo (Ctrl+Z)")).toBeDisabled();
  expect(before).not.toBe("");
});

test("who may only look can open and export a map", async ({ page, browser, server }) => {
  await openWithData(page, server);
  await makeMap(page);
  const { hash, search } = new URL(page.url());
  await page.goto("/");
  await page.getByRole("button", { name: "More" }).click();
  await page.getByRole("menuitem", { name: "Use from other computers…" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("switch").click();
  const address = server.url.replace("127.0.0.1", "127.0.0.2");
  await expect(dialog.getByText(address)).toBeVisible();
  await dialog.getByLabel(/Allow changes only from this computer/).click();
  await expect(dialog).toContainText("They cannot change anything.");

  const guest = await (await browser.newContext()).newPage();
  await guest.route(/^https:/, (route) => route.abort());
  await guest.goto(`${address}/${search}${hash}`);
  await expect(title(guest)).toBeVisible({ timeout: 30_000 });
  await expect(guest.getByText("Only for viewing and exporting")).toBeVisible();
  await title(guest).click();
  await expect(guest.getByLabel("Text", { exact: true })).toBeDisabled();
  await expect(guest.getByRole("button", { name: "Remove Parcels" })).toBeDisabled();
  await expect(guest.getByRole("button", { name: "Add layer" })).toBeHidden();
  await check(guest, "a map for looking at");
  await guest.getByRole("button", { name: "Export", exact: true }).click();
  await guest
    .getByRole("dialog")
    .getByRole("button", { name: /^Export/ })
    .click();
  await expect(guest.getByRole("dialog").getByRole("link", { name: /Save|Download/ })).toBeVisible({
    timeout: 60_000,
  });

  await dialog.getByLabel(/Allow changes only from this computer/).click();
  await dialog.getByRole("switch").click();
  await expect(dialog.getByText(address)).toBeHidden();
});
