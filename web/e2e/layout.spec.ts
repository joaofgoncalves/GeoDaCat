import { expect, type Page } from "@playwright/test";
import { openWithData, test } from "./helpers";

type Pane = "sources" | "details" | "map" | "results" | "workspace";

async function size(page: Page, pane: Pane) {
  const box = await page.locator(`[data-panel]#${pane}`).boundingBox();
  if (!box) throw new Error(`${pane} is not there`);
  return { width: Math.round(box.width), height: Math.round(box.height) };
}
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const rail = (page: Page) => page.getByRole("navigation", { name: "Closed panel at the left" });

test("the panels at the sides close sideways, and are closed again after a reload", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  const before = { left: await size(page, "sources"), details: await size(page, "details") };
  const narrow = (await size(page, "workspace")).width;
  await expect(page.locator(".table-head")).not.toContainText("Theme");

  await button(page, "Collapse the left panel").click();
  await expect.poll(async () => (await size(page, "sources")).width).toBeLessThan(45);
  await expect(button(page, "Open the left panel")).toBeFocused();
  await page.keyboard.press("Control+i");
  await expect.poll(async () => (await size(page, "details")).width).toBeLessThan(45);
  expect((await size(page, "workspace")).width).toBeGreaterThan(narrow + 450);
  // There is room for more columns now.
  await expect(page.locator(".table-head")).toContainText("Theme");

  await page.getByRole("option", { name: /Roads/ }).click();
  await expect(button(page, "Open the details")).toContainText("Roads");

  await page.reload();
  await expect(page.getByText("8 datasets", { exact: true })).toBeVisible();
  expect((await size(page, "sources")).width).toBeLessThan(45);

  // Each section is one click away.
  await rail(page).getByRole("button", { name: "Filters" }).click();
  await expect(page.getByRole("button", { name: "Filters", exact: true })).toBeInViewport();
  expect((await size(page, "sources")).width).toBe(before.left.width);
  await page.getByRole("checkbox", { name: "Imagery" }).check();
  await page.keyboard.press("Control+b");
  await expect(rail(page).getByRole("button", { name: "Filters, 1 is set" })).toBeVisible();
  await page.keyboard.press("Control+b");
  await button(page, "Open the details").click();
  expect((await size(page, "details")).width).toBe(before.details.width);
  await button(page, "Clear all").or(button(page, "Remove the filter Imagery")).first().click();
});

test("map and list close up and down, and each can have all the space", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  const panes = ["sources", "details", "map", "results"] as const;
  const sizes = async () => Promise.all(panes.map((pane) => size(page, pane)));
  const before = await sizes();

  await button(page, "Give the list all the space").click();
  await expect.poll(async () => (await size(page, "map")).height).toBeLessThan(35);
  expect((await size(page, "results")).height).toBeGreaterThan(700);
  expect((await size(page, "results")).width).toBeGreaterThan(1300);
  await button(page, "Back to the panels as they were").click();
  await expect.poll(sizes).toEqual(before);

  await button(page, "Give the map all the space").click();
  await expect.poll(async () => (await size(page, "results")).height).toBeLessThan(45);
  expect((await size(page, "map")).height).toBeGreaterThan(700);
  await expect(page.getByText("8 datasets", { exact: true })).toBeVisible(); // still says so

  // One of the two always stays: closing the map opens the list.
  await button(page, "Collapse the map").click();
  await expect.poll(async () => (await size(page, "map")).height).toBeLessThan(35);
  await page.getByRole("option", { name: /Parcels/ }).click();
  await button(page, "Open the details").click();
  await button(page, "More actions").click();
  await page.getByRole("menuitem", { name: "Show on map" }).click();
  await expect.poll(async () => (await size(page, "map")).height).toBeGreaterThan(200);
  await button(page, "Open the left panel").click();
});

test("a panel also closes by dragging its edge", async ({ page, server }) => {
  await openWithData(page, server);
  const { width } = await size(page, "sources");
  const edge = page.getByRole("separator").first();
  const box = await edge.boundingBox();
  if (!box) throw new Error("There is no edge");
  const y = box.y + box.height / 2;
  const drag = async (from: number, to: number) => {
    await page.mouse.move(from, y);
    await page.mouse.down();
    await page.mouse.move(to, y, { steps: 6 });
    await page.mouse.up();
  };
  await drag(box.x, 20);
  await expect(button(page, "Open the left panel")).toBeVisible();
  await button(page, "Open the left panel").click();
  await expect.poll(async () => (await size(page, "sources")).width).toBeGreaterThan(195);
  expect((await size(page, "sources")).width).toBeLessThanOrEqual(width);
});

test("compact rows and folded filters leave more in sight", async ({ page, server }) => {
  await openWithData(page, server);
  const row = page.getByRole("option", { name: /Roads/ });
  const height = async () => (await row.boundingBox())?.height ?? 0;
  const roomy = await height();
  await button(page, "Compact").click();
  await expect.poll(height).toBeLessThan(roomy - 10);
  await button(page, "Table").click();
  await expect.poll(height).toBe(roomy);

  const imagery = page.getByRole("checkbox", { name: "Imagery" });
  await button(page, "Fold all filters").click();
  await expect(imagery).toBeHidden();
  await page.reload();
  await expect(page.getByText("8 datasets", { exact: true })).toBeVisible();
  await expect(imagery).toBeHidden();
  await button(page, "Unfold all filters").click();
  await expect(imagery).toBeVisible();
});
