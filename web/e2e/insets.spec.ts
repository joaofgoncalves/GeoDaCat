import { expect, type Locator, type Page } from "@playwright/test";
import { check, openWithData, test } from "./helpers";

const scaleOf = async (field: Locator) =>
  Number((await field.inputValue()).replaceAll(/[^\d.]/g, ""));

async function middleOf(one: Locator) {
  const box = await one.boundingBox();
  if (!box) throw new Error("not on the page");
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

/** Pulls with the mouse, and says what the page looks like before the button is let go. */
async function pull(page: Page, from: { x: number; y: number }, by: [number, number]) {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + by[0] / 2, from.y + by[1] / 2);
  await page.mouse.move(from.x + by[0], from.y + by[1]);
}

test("an inset follows the hand, and so does its area on the map", async ({ page, server }) => {
  await openWithData(page, server);
  await page.getByRole("option", { name: /^Raster DTM_25m_2021/ }).click();
  await page.getByRole("button", { name: "Make a map" }).click();
  const view = page.getByRole("region", { name: /^Page of/ });
  await expect(view.locator(".page-frame img")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("combobox", { name: "Add", exact: true }).selectOption("Detail inset");
  const inset = view.getByRole("button", { name: "Detail inset" });
  const picture = inset.locator("img");
  const isStill = () => expect(picture).toHaveAttribute("style", /^(?!.*transform)/);
  await expect(picture).toBeVisible({ timeout: 30_000 });
  const bar = page.getByRole("toolbar", { name: "Zoom of the map" });
  const scale = bar.getByRole("textbox", { name: "Scale of the map" });
  await expect(bar.getByRole("combobox", { name: "Map to zoom" })).toHaveValue("inset1");
  await check(page, "an inset with its area");

  // The wheel zooms at once, in small steps, and all of it is one step for Undo.
  const before = await scaleOf(scale);
  const middle = await middleOf(inset);
  await page.mouse.move(middle.x + 10, middle.y);
  await page.mouse.wheel(0, -100);
  await expect(picture).toHaveAttribute("style", /transform: translate\(.*scale\(1\.1/);
  const once = await scaleOf(scale);
  expect(once / before).toBeGreaterThan(0.75);
  expect(once / before).toBeLessThan(0.95);
  await page.mouse.wheel(0, -100);
  await isStill(); // the sharp picture is there
  expect(await scaleOf(scale)).toBeLessThan(once);
  await page.getByTitle("Undo (Ctrl+Z)").click();
  await expect.poll(() => scaleOf(scale)).toBe(before);
  await isStill();

  // Dragged, it is under the hand before the button is let go.
  await pull(page, middle, [30, 12]);
  await expect(picture).toHaveAttribute("style", /transform: translate\((29|30)[\d.]*px, 1[12]/);
  await page.mouse.up();
  await isStill();

  // The area on the main map goes where it is put, and gets larger at its corners.
  const area = view.locator(".detail-area .grip");
  const place = await middleOf(area);
  await pull(page, place, [-40, 25]);
  await page.mouse.up();
  await expect
    .poll(async () => {
      const moved = await middleOf(area);
      return Math.hypot(moved.x - place.x + 40, moved.y - place.y - 25);
    })
    .toBeLessThan(1.5);
  await isStill();
  const corner = await middleOf(view.locator(".detail-area .corner").nth(2));
  await pull(page, corner, [30, 24]);
  await page.mouse.up();
  await expect.poll(() => scaleOf(scale)).toBeGreaterThan(before * 1.3);
  await isStill();

  // The keys do the same.
  const wide = await scaleOf(scale);
  await inset.press("+");
  await expect.poll(() => scaleOf(scale)).toBeLessThan(wide);
  await inset.press("ArrowLeft");
  await page.keyboard.press("Control+Z"); // both keys were one movement
  await expect.poll(() => scaleOf(scale)).toBe(wide);
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();
});
