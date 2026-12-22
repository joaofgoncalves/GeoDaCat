import { mkdirSync, renameSync } from "node:fs";
import { resolve } from "node:path";
import { expect, type Page } from "@playwright/test";
import { check, openSettings, openWithData, test } from "./helpers";

// Readers from map and table tests can hold Town.gpkg open on Windows.
test.use({ catalogue: "moves" });

const option = (page: Page, name: string) => page.getByRole("option", { name: new RegExp(name) });
const panel = (page: Page, name: string) => page.getByRole("region", { name, exact: true });
const toolbar = (page: Page) => page.getByRole("toolbar", { name: "Selected datasets" });

async function undo(page: Page, message: string) {
  const toast = page.getByRole("status").filter({ hasText: message });
  await toast.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByText("Undone.")).toBeVisible();
}

test("select several datasets, tag them, filter by the tag and take it back", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  await option(page, "Parcels").click();
  await option(page, "Trees").click({ modifiers: ["Shift"] });
  await expect(toolbar(page)).toContainText("4 selected");
  await option(page, "Satellite").click({ modifiers: ["ControlOrMeta"] });
  await expect(toolbar(page)).toContainText("3 selected");

  await toolbar(page).getByRole("button", { name: "Tags" }).click();
  await page.getByRole("dialog").getByRole("combobox").fill("town hall, 2023");
  await page.keyboard.press("Enter");
  await expect(page.getByText("“town hall”, “2023” put on 3 datasets.")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("checkbox", { name: "town hall" }).check();
  await expect(page.getByText("3 datasets", { exact: true })).toBeVisible();
  await expect(toolbar(page)).toBeHidden(); // other results, so nothing is selected any more

  // All results at once, with the keyboard.
  await page.getByRole("listbox", { name: "3 datasets" }).press("ControlOrMeta+a");
  await expect(toolbar(page)).toContainText("3 selected");
  await toolbar(page).getByRole("button", { name: "Edit" }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel("Source or author").fill("Town hall of Câmara");
  await form.getByRole("button", { name: "Take the tag 2023 away" }).click();
  await expect(form.getByText("will be taken away")).toBeVisible();
  await form.getByRole("combobox", { name: "Add a tag" }).fill("checked");
  await page.keyboard.press("Enter");
  await expect(form.getByText("will be on all")).toBeVisible();
  await check(page, "editing several datasets");
  await form.getByRole("combobox", { name: "Add a tag" }).fill("not yet confirmed");
  await form.getByRole("button", { name: "Change 3 datasets" }).click();
  await expect(page.getByRole("checkbox", { name: "not yet confirmed" })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "2023" })).toHaveCount(0);
  await undo(page, "The description and tags of 3 datasets were changed.");
  await expect(page.getByRole("checkbox", { name: "checked", exact: true })).toHaveCount(0);

  await page.getByRole("button", { name: "Menu", exact: true }).click();
  await page.getByRole("menuitem", { name: "Recent changes…" }).click();
  const steps = page.getByRole("dialog").getByRole("listitem");
  await expect(steps).toHaveCount(2);
  await steps.nth(1).getByRole("button", { name: "Undo" }).click();
  await expect(steps.getByText("Undone", { exact: true })).toHaveCount(2);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Show everything" }).click();
  await expect(page.getByText("8 datasets", { exact: true })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "town hall" })).toHaveCount(0);
});

test("projects: from the selection, by dragging, and from folders", async ({ page, server }) => {
  await openWithData(page, server);
  const projects = panel(page, "Projects");
  await projects.getByRole("button", { name: "New project" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Flood study");
  await page.keyboard.press("Enter");
  const flood = projects.getByRole("button", { name: /^Flood study/ });
  await expect(flood).toContainText("0");

  await option(page, "Roads").dragTo(flood);
  await expect(page.getByText("1 dataset added to “Flood study”.")).toBeVisible();
  await expect(flood).toContainText("1");
  await flood.click();
  await expect(page.getByText("1 dataset", { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/project=/);

  const details = panel(page, "Details");
  await option(page, "Roads").click();
  await details.getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Title").fill("Roads of the valley");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(details.getByRole("heading", { name: /Roads of the valley/ })).toBeVisible();
  await expect(option(page, "Roads of the valley")).toBeVisible();
  await details.getByRole("button", { name: "Take it out of Flood study" }).click();
  await expect(page.getByText("This project is still empty.")).toBeVisible();

  await panel(page, "Sources").getByRole("button", { name: "Actions for Câmara" }).click();
  await page.getByRole("menuitem", { name: "Make projects from folders…" }).click();
  await page.getByRole("button", { name: "Make projects" }).click();
  await expect(page.getByText("“Câmara” was made, with 8 datasets.")).toBeVisible();
  await projects.getByRole("button", { name: "Show the folders in Câmara" }).click();
  await projects.getByRole("button", { name: /^Imagery/ }).click();
  await expect(page.getByText("2 datasets", { exact: true })).toBeVisible();

  for (const name of ["Câmara", "Flood study"]) {
    await projects.getByRole("button", { name: `Actions for ${name}` }).click();
    await page.getByRole("menuitem", { name: "Remove…" }).click();
    await page.getByRole("button", { name: "Remove", exact: true }).click();
    await expect(projects.getByRole("button", { name: `Actions for ${name}` })).toHaveCount(0);
  }
  await expect(page.getByText("8 datasets", { exact: true })).toBeVisible();
});

test("a saved search comes back with one click", async ({ page, server }) => {
  await openWithData(page, server);
  await page.getByRole("button", { name: /^Vector/ }).click();
  await expect(page.getByText("4 datasets", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Save search" }).click();
  await page.getByLabel("Name", { exact: true }).fill("All vectors");
  await page.keyboard.press("Enter");
  const saved = panel(page, "Saved searches");
  const entry = saved.getByRole("button", { name: /^All vectors/ });
  await expect(entry).toContainText("4");
  await page.getByRole("button", { name: "Remove the filter Vector" }).click();
  await expect(page.getByText("8 datasets", { exact: true })).toBeVisible();
  await entry.click();
  await expect(page.getByText("4 datasets", { exact: true })).toBeVisible();
  await saved.getByRole("button", { name: "Actions for All vectors" }).click();
  await page.getByRole("menuitem", { name: "Remove" }).click();
  await expect(saved).toBeHidden();
});

test("files that were moved are found again, and a backup brings everything back", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  await option(page, "Roads").click();
  await page.getByRole("combobox", { name: "Add a tag" }).fill("important");
  await page.keyboard.press("Enter");
  await expect(page.getByText("“important” put on 1 dataset.")).toBeVisible();

  await openSettings(page, "Backups");
  await page.getByRole("button", { name: "Back up now" }).click();
  await expect(page.getByText("The backup was made and checked.")).toBeVisible();
  await page.keyboard.press("Escape");

  const away = resolve(server.work, "Archive");
  mkdirSync(away);
  renameSync(resolve(server.demo, "Town hall"), resolve(away, "Old town hall"));
  await panel(page, "Sources").getByRole("button", { name: "Scan all sources" }).click();
  await page.getByRole("button", { name: "3 files need attention" }).click();
  await page.getByRole("button", { name: "Find them again…" }).click();
  await page.getByRole("radio", { name: /In a folder/ }).check();
  await page.getByLabel("Folder", { exact: true }).fill(away);
  await page.getByRole("button", { name: "Look for them" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("2 files were found. Nothing has been changed yet.");
  await expect(dialog).toContainText("will be added as a source");
  await dialog.getByRole("button", { name: "Repair 2 files" }).click();
  await expect(page.getByText("2 files were repaired.")).toBeVisible();
  await expect(panel(page, "Sources").getByRole("button", { name: /^Archive/ })).toContainText("3");
  await expect(panel(page, "Details")).toContainText("Old town hall");
  await expect(panel(page, "Details")).toContainText("important");

  await openSettings(page, "Backups");
  const byHand = dialog.getByRole("listitem").filter({ hasText: "Made by hand" });
  await byHand.getByRole("button", { name: "Restore…" }).click();
  await expect(dialog).toContainText("It is whole, and holds 1 source with 8 datasets. Tags: 1.");
  await dialog.getByRole("button", { name: "Go back to it" }).click();
  await expect(page.getByText("The catalogue was restored.")).toBeVisible();
  await expect(panel(page, "Sources").getByRole("button", { name: /^Archive/ })).toHaveCount(0);
  await expect(page.getByRole("checkbox", { name: "important" })).toBeVisible();

  // The other tests want their files back.
  renameSync(resolve(away, "Old town hall"), resolve(server.demo, "Town hall"));
});
