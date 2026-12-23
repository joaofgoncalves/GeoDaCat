import { join } from "node:path";
import { expect } from "@playwright/test";
import { askForFolder, check, onWindows, openWithData, test } from "./helpers";

test("a folder of another computer is found by walking through the network", async ({
  page,
  server,
}) => {
  test.skip(!onWindows, "Linux cannot ask for computers");
  await openWithData(page, server);
  await askForFolder(page);
  const dialog = page.getByRole("dialog");
  const add = dialog.getByRole("button", { name: "Add and scan" });
  const field = dialog.getByLabel("Folder", { exact: true });
  await dialog.getByRole("button", { name: "Network", exact: true }).click();
  await expect(dialog.getByRole("button", { name: /Maps on OFFICE/ })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "TOWN-SERVER" })).toBeVisible();
  await check(page, "the network");

  await dialog.getByRole("button", { name: "TOWN-SERVER" }).click();
  await expect(dialog.getByRole("button", { name: "Open in Explorer" })).toBeVisible();
  await check(page, "a computer that wants a password");
  await dialog.getByRole("button", { name: "Up one level" }).click();

  await dialog.getByLabel("Name or address of a computer").fill("nobody");
  await page.keyboard.press("Enter");
  await expect(dialog.getByRole("alert")).toContainText("nobody does not answer");
  await dialog.getByRole("button", { name: "Up one level" }).click();

  await dialog.getByRole("button", { name: "STUDIO-NAS" }).click();
  await expect(dialog.getByRole("button", { name: "Archive" })).toBeVisible();
  await expect(field).toHaveValue("");
  await expect(add).toBeDisabled(); // a computer is no folder
  await dialog.getByRole("button", { name: "Satellite" }).click();
  await expect(field).toHaveValue("\\\\STUDIO-NAS\\Satellite");
  await dialog.getByRole("button", { name: "Landsat" }).click();
  await expect(field).toHaveValue("\\\\STUDIO-NAS\\Satellite\\Landsat");
  await expect(add).toBeEnabled();
  await dialog.getByRole("button", { name: "This computer" }).click();
  await expect(dialog.getByRole("button", { name: /^C:/ })).toBeVisible();
});

test("on Linux, a folder of another computer is found once it is connected", async ({
  page,
  server,
}) => {
  test.skip(onWindows, "Windows finds computers by itself");
  await openWithData(page, server);
  await askForFolder(page);
  const dialog = page.getByRole("dialog");
  const field = dialog.getByLabel("Folder", { exact: true });
  await dialog.getByRole("button", { name: "Network", exact: true }).click();
  await check(page, "the network");
  await dialog.getByRole("button", { name: "Satellite on STUDIO-NAS" }).click();
  await expect(field).toHaveValue(join(server.work, "Satellite"));

  await dialog.getByRole("button", { name: "Network", exact: true }).click();
  await dialog.getByLabel("Name or address of a computer").fill("other-nas");
  await page.keyboard.press("Enter");
  await expect(dialog).toContainText("Open it in the file manager and sign in there");
  await check(page, "a computer that is not connected");
  await dialog.getByRole("button", { name: "Up one level" }).click();

  await dialog.getByLabel("Name or address of a computer").fill("studio-nas");
  await page.keyboard.press("Enter");
  await dialog.getByRole("button", { name: "Satellite", exact: true }).click();
  await dialog.getByRole("button", { name: "Landsat" }).click();
  await expect(field).toHaveValue(join(server.work, "Satellite", "Landsat"));
  await dialog.getByRole("button", { name: "This computer" }).click();
  await expect(dialog.getByRole("button", { name: "Whole computer (/)" })).toBeVisible();
});
