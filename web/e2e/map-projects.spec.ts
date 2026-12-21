import { expect } from "@playwright/test";
import { check, openWithData, test } from "./helpers";

test("maps are grouped in projects, together with data", async ({ page, server }) => {
  await openWithData(page, server);
  for (const name of ["Depth", "Extent", "Sketch"]) {
    await page.request.post("/api/maps", { data: { name, document: {} } });
  }
  await page.getByRole("button", { name: "Maps", exact: true }).click();
  const places = page.getByRole("navigation", { name: "Projects" });
  const cards = page.locator(".map-card");
  await expect(cards.filter({ hasText: /Depth|Extent|Sketch/ })).toHaveCount(3);

  // A project made on the way, with one map in it.
  await page.getByRole("button", { name: "Move to project: Depth" }).click();
  await page.getByRole("button", { name: "New project…" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Flood study");
  await dialog.getByRole("button", { name: "Make project" }).click();
  await expect(places.getByRole("button", { name: /^Flood study/ })).toContainText("1");
  await expect(cards.filter({ hasText: "Depth" })).toContainText("Flood study");

  // Two at once, by dragging one of the picked cards.
  await page.getByRole("checkbox", { name: "Pick Extent" }).check();
  await page.getByRole("checkbox", { name: "Pick Sketch" }).check();
  await check(page, "the list of maps");
  await cards
    .filter({ hasText: "Extent" })
    .dragTo(places.getByRole("button", { name: /^Flood study/ }));
  await expect(page.getByText("2 maps moved to “Flood study”.")).toBeVisible();
  await expect(places.getByRole("button", { name: /^Flood study/ })).toContainText("3");

  // The project alone, found again after a map was open and after a reload.
  await places.getByRole("button", { name: /^Flood study/ }).click();
  await expect(page.getByRole("heading", { name: "Flood study" })).toBeVisible();
  await expect(cards).toHaveCount(3);
  await page.getByLabel("Find a map").fill("dep");
  await expect(cards).toHaveCount(1);
  await page.locator(".map-card-open").click();
  await expect(page.locator(".in-project")).toHaveText("Flood study");
  await page.getByRole("button", { name: "Back to the maps" }).click();
  await expect(cards).toHaveCount(3);
  await page.reload();
  await expect(cards).toHaveCount(3);

  // Out of the project again, and back.
  await page.getByRole("checkbox", { name: "Pick Sketch" }).check();
  const bar = page.getByRole("toolbar", { name: "Actions for the picked maps" });
  await bar.getByRole("button", { name: "Move to project" }).click();
  await page.getByRole("button", { name: "Take out of its project" }).click();
  await expect(cards).toHaveCount(2);
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(cards).toHaveCount(3);

  // The data of the project leads to its maps.
  await page.getByRole("button", { name: "Actions for Flood study" }).click();
  await page.getByRole("menuitem", { name: /^Show its data/ }).click();
  await page.getByRole("button", { name: "3 maps" }).click();
  await expect(cards).toHaveCount(3);

  // Without the project, the maps are still there.
  await page.getByRole("button", { name: "Actions for Flood study" }).click();
  await page.getByRole("menuitem", { name: "Remove…" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
  await expect(page.getByRole("heading", { name: "All maps" })).toBeVisible();
  await expect(cards.filter({ hasText: /Depth|Extent|Sketch/ })).toHaveCount(3);
});
