import { join } from "node:path";
import { expect } from "@playwright/test";
import { onWindows, openSettings, openWithData, test } from "./helpers";

test.beforeEach(async ({ page, server }) => openWithData(page, server));

test("sources are listed by name or by full path", async ({ page, server }) => {
  const tree = page.getByRole("region", { name: "Sources" });
  const path = join(server.work, "Câmara");
  const hall = join(path, "Town hall");
  await tree.getByRole("button", { name: "Show the folders in Câmara" }).click();
  await expect(tree.getByRole("button", { name: /^Town hall/ })).toBeVisible();

  const view = tree.getByRole("button", { name: "How sources are listed" });
  await view.click();
  await page.getByRole("menuitemradio", { name: "Full paths" }).click();
  await page.getByRole("menuitemcheckbox", { name: "Group by drive" }).click();
  await page.keyboard.press("Escape");
  await expect(tree.locator(".row-name .name", { hasText: path }).first()).toHaveText(path);
  await expect(tree.getByText(hall, { exact: true })).toBeVisible();
  if (onWindows)
    await expect(tree.getByText(path.slice(0, 2).toUpperCase(), { exact: true })).toBeVisible();
  await expect(page.getByRole("option", { name: /Parcels/ })).toContainText(hall);

  await page.reload(); // the choice is remembered
  await expect(tree.locator(".row-name .name", { hasText: path }).first()).toBeVisible();
  await view.click();
  await page.getByRole("menuitemradio", { name: "Names" }).click();
  await page.getByRole("menuitemcheckbox", { name: "Group by drive" }).click();
  await page.keyboard.press("Escape");
  await expect(tree.getByRole("button", { name: /^Câmara/ })).toBeVisible();
});

test("another computer searches the catalogue, and changes only what it may", async ({
  page,
  browser,
  server,
}) => {
  await page.getByRole("button", { name: "Actions for Câmara" }).click();
  await page.getByRole("menuitem", { name: "Options…" }).click();
  await page.getByLabel("Path for other computers").fill("\\\\NAS\\GIS");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();

  await openSettings(page, "Other computers");
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("switch").click(); // moves when the server agrees
  const address = server.url.replace("127.0.0.1", "127.0.0.2");
  await expect(dialog.getByText(address)).toBeVisible();
  if (onWindows) await expect(dialog).toContainText("Windows treats the network “Café” as public");
  else {
    await expect(dialog).toContainText("This computer has a firewall (ufw)");
    await expect(dialog.getByText(/^sudo ufw allow .*port \d+ proto tcp$/)).toBeVisible();
  }
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Open to other computers" })).toBeVisible();

  const guest = await (await browser.newContext()).newPage();
  await guest.route(/^https:/, (route) => route.abort());
  await guest.goto(address);
  await expect(guest.getByText(/^Catalogue on /)).toBeVisible();
  await expect(guest.getByRole("button", { name: "Add folder" })).toBeVisible();
  await guest.getByRole("option", { name: /Parcels/ }).click();
  const details = guest.getByRole("region", { name: "Details" });
  await expect(details.getByText("\\\\NAS\\GIS\\Town hall\\Town.gpkg")).toBeVisible();
  await details.getByRole("button", { name: "Open folder" }).click();
  await expect(guest.getByRole("dialog")).toContainText(
    onWindows ? "Install GeoDaCat Client" : "Install GeoDaCat on this computer too",
  );
  await guest.getByRole("dialog").getByText("Close", { exact: true }).click();

  await page.getByRole("button", { name: "Open to other computers" }).click();
  await dialog.getByLabel(/Allow changes only from this computer/).click();
  await expect(dialog).toContainText("They cannot change anything.");
  await guest.reload();
  await expect(guest.getByRole("option", { name: /Parcels/ })).toBeVisible();
  await expect(guest.getByRole("button", { name: "Add folder" })).toBeHidden();
  await guest.getByRole("button", { name: "Actions for Câmara" }).click();
  await expect(guest.getByRole("menuitem", { name: "Copy path" })).toBeVisible();
  await expect(guest.getByRole("menuitem", { name: "Remove…" })).toBeHidden();

  await dialog.getByLabel(/Allow changes only from this computer/).click();
  await expect(dialog).toContainText("Others can also add");
  await dialog.getByRole("switch").click();
  await expect(dialog.getByText(address)).toBeHidden();
  await expect(guest.goto(address)).rejects.toThrow();
});
