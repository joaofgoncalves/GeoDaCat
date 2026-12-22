import { expect, type Locator, type Page } from "@playwright/test";
import { check, openWithData, test } from "./helpers";

/** Goes on with Tab until the control has the focus, and looks whether every stop can be seen. */
async function tabTo(page: Page, target: Locator, key = "Tab") {
  await expect(target).toBeVisible();
  for (let i = 0; i < 90; i++) {
    if (await target.evaluate((one) => one === document.activeElement)) return;
    await page.keyboard.press(key);
    const unseen = await page.evaluate(() => {
      const one = document.activeElement;
      if (!one || one === document.body || one instanceof HTMLIFrameElement) return "";
      const look = getComputedStyle(one);
      const shown = look.outlineStyle !== "none" || look.boxShadow !== "none";
      return shown ? "" : one.outerHTML.slice(0, 160);
    });
    expect(unseen, "a stop without a visible focus").toBe("");
  }
  throw new Error(`Tab never reaches ${target}`);
}

test("a map from start to file with the keyboard alone", async ({ page, server }) => {
  await openWithData(page, server);
  await tabTo(page, page.getByRole("button", { name: "Go to the results" }));
  await page.keyboard.press("Enter");
  await expect(page.getByRole("listbox")).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("option", { selected: true })).toContainText("DTM_25m_2021");
  await tabTo(page, page.getByRole("button", { name: "Make a map" }));
  await page.keyboard.press("Enter");
  const view = page.getByRole("region", { name: /^Page of/ });
  await expect(view.locator(".page-frame img")).toBeVisible({ timeout: 30_000 });

  await tabTo(page, page.getByRole("button", { name: "Add layer" }));
  await page.keyboard.press("Enter");
  await tabTo(page, page.getByLabel("Search the catalogue"));
  await page.keyboard.type("Parcels");
  await tabTo(page, page.getByRole("checkbox", { name: /Parcels/ }));
  await page.keyboard.press("Space");
  await tabTo(page, page.getByRole("button", { name: "Add 1 layer" }));
  await page.keyboard.press("Enter");
  const layers = page.locator(".layer-row .layer-name");
  await expect(layers).toHaveCount(2);

  // Order, look and wording.
  await tabTo(page, layers.first());
  await page.keyboard.press("Alt+ArrowDown");
  await expect(layers.first()).toHaveText("DTM_25m_2021");
  await page.keyboard.press("Alt+ArrowUp");
  await expect(layers.first()).toHaveText("Parcels");
  await page.keyboard.press("Enter");
  await tabTo(page, page.getByLabel(/^Opacity/));
  await page.keyboard.press("ArrowLeft");
  await expect(page.getByText(/^Opacity: 9\d %/)).toBeVisible();
  const title = page
    .getByRole("complementary", { name: "Layers" })
    .getByRole("button", { name: /^Title/ });
  await tabTo(page, title, "Shift+Tab");
  await page.keyboard.press("Enter");
  await tabTo(page, page.getByLabel("Text", { exact: true }));
  await page.keyboard.press("Control+A");
  await page.keyboard.type("Parcels on the relief");
  await expect(title).toContainText("Parcels on the relief");

  // Closer, out to a file, and the focus comes back.
  const closer = page.getByRole("toolbar").getByRole("button", { name: "Zoom in" });
  const scale = page.getByRole("textbox", { name: "Scale of the map" });
  const before = await scale.inputValue();
  await tabTo(page, closer, "Shift+Tab");
  await page.keyboard.press("Enter");
  await expect(scale).not.toHaveValue(before);
  const open = page.getByRole("button", { name: "Export", exact: true });
  await tabTo(page, open, "Shift+Tab");
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await tabTo(page, dialog.getByRole("button", { name: "Export", exact: true }));
  await page.keyboard.press("Enter");
  await tabTo(page, dialog.getByRole("link", { name: "Save the file" }));
  const download = page.waitForEvent("download");
  await page.keyboard.press("Enter");
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(open).toBeFocused();
});

test("layers are dragged, and the zoom bar changes the chosen map", async ({ page, server }) => {
  await openWithData(page, server);
  await page.getByRole("option", { name: /^Raster DTM_25m_2021/ }).click();
  await page.getByRole("button", { name: "Make a map" }).click();
  await page.getByRole("button", { name: "Add layer" }).click();
  for (const name of ["Parcels", "Roads"]) {
    await page.getByLabel("Search the catalogue").fill(name);
    await page.getByRole("checkbox", { name: new RegExp(name) }).check();
  }
  await page.getByRole("button", { name: "Add 2 layers" }).click();
  const rows = page.locator(".layer-row");
  await expect(rows).toHaveCount(3);
  const names = () => rows.locator(".layer-name").allTextContents();
  const before = await names();
  await rows.nth(2).dragTo(rows.nth(0), { targetPosition: { x: 60, y: 2 } });
  await expect.poll(names).toEqual([before[2], before[0], before[1]]);
  await page.keyboard.press("Control+Z");
  await expect.poll(names).toEqual(before);

  const bar = page.getByRole("toolbar", { name: "Zoom of the map" });
  const scale = bar.getByRole("textbox", { name: "Scale of the map" });
  await bar.getByRole("button", { name: "Choose a round scale" }).click();
  await page.getByRole("menuitem", { name: "1 : 25\u2009000", exact: true }).click();
  await expect(scale).toHaveValue("25\u2009000");
  await bar.getByRole("button", { name: "Zoom out" }).click();
  await expect(scale).toHaveValue("30\u2009000");
  await bar.getByRole("slider", { name: "Zoom" }).press("ArrowRight");
  await expect(scale).toHaveValue("25\u2009000");
  await bar.getByRole("slider", { name: "Zoom" }).press("End");
  await expect(scale).toHaveValue("100");
  await expect(page.getByTitle("Undo (Ctrl+Z)")).toBeEnabled();
  await page.keyboard.press("Control+Z");
  await expect(scale).toHaveValue("25\u2009000");
  await scale.fill("1:42000");
  await scale.press("Enter");
  await expect(scale).toHaveValue("42\u2009000");
  await bar.getByRole("button", { name: "Fit to layers" }).click();
  await expect(scale).not.toHaveValue("42\u2009000");
});

test("a late answer does not undo what was done meanwhile", async ({ page, server }) => {
  await openWithData(page, server);
  await page.getByRole("option", { name: /Land_cover_2018/ }).click();
  await page.getByRole("button", { name: "Make a map" }).click();
  const scale = page.getByRole("textbox", { name: "Scale of the map" });
  await scale.fill("1000000");
  await scale.press("Enter");
  let answer = () => {};
  const held = new Promise<void>((resolve) => {
    answer = resolve;
  });
  await page.route("**/api/maps/fit", async (route) => {
    await held;
    await route.continue();
  });
  await page.getByRole("button", { name: "Fit to layers" }).click();
  const eye = page.getByRole("button", { name: "Show Land_cover_2018" });
  await eye.click();
  await expect(eye).toHaveAttribute("aria-pressed", "false");
  answer();
  await expect(scale).not.toHaveValue("1\u2009000\u2009000");
  await expect(eye).toHaveAttribute("aria-pressed", "false");
});

test("online basemaps are asked about once", async ({ page, server }) => {
  const asked: boolean[] = [];
  // The answer is kept from the server, so that no test needs the internet.
  await page.route("**/api/maps/draw/frame", async (route) => {
    const wanted = route.request().postDataJSON();
    asked.push(wanted.online);
    await route.continue({ postData: { ...wanted, online: false } });
  });
  await openWithData(page, server);
  await page.getByRole("option", { name: /^Raster DTM_25m_2021/ }).click();
  await page.getByRole("button", { name: "Make a map" }).click();
  const map = page
    .getByRole("region", { name: /^Page of/ })
    .getByRole("button", { name: /^Map\./ });
  await map.click();
  const background = (name: string) => page.getByRole("radio", { name, exact: true });
  const allow = page.getByRole("button", { name: "Allow online basemaps" });
  await background("Outline (offline)").check();
  await expect(allow).toBeHidden();
  await background("Light grey").check();
  await expect(allow).toBeVisible();
  await check(page, "the question about online basemaps");
  expect(asked).not.toContain(true);
  await allow.click();
  await expect.poll(() => asked.at(-1)).toBe(true);
  await expect(page.getByText(/Basemap unavailable here/)).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();
  await page.reload();
  await map.click();
  await expect(background("Light grey")).toBeChecked();
  await expect(allow).toBeHidden();
  await page.getByLabel("Use online basemaps").click();
  await expect.poll(() => asked.at(-1)).toBe(false);
});

test("a dataset names its maps, and a removal warns about them", async ({ page, server }) => {
  await openWithData(page, server);
  await page.getByRole("option", { name: /Land_cover_2018/ }).click();
  await page.getByRole("button", { name: "Make a map" }).click();
  const name = page.getByRole("textbox", { name: "Name of the map" });
  await name.fill("Cover for the report");
  await name.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();
  await page.getByRole("button", { name: "Back to the maps" }).click();
  const card = page.getByRole("button", { name: /^Cover for the report/ });
  await expect(card.locator("img")).toHaveJSProperty("complete", true);
  await expect
    .poll(() => card.locator("img").evaluate((i: HTMLImageElement) => i.naturalWidth))
    .toBeGreaterThan(100);

  await page.getByRole("button", { name: "Data", exact: true }).click();
  await page.getByRole("option", { name: /Land_cover_2018/ }).click();
  const details = page.locator(".details");
  await expect(details.getByText(/^In these maps \(\d+\)$/)).toBeVisible();
  await check(page, "details with maps");
  await page.getByRole("button", { name: "Actions for Câmara" }).click();
  await page.getByRole("menuitem", { name: "Remove…" }).click();
  await expect(page.getByRole("dialog").getByText(/would lose layers/)).toBeVisible();
  await page.keyboard.press("Escape");
  await details.getByRole("button", { name: "Cover for the report" }).click();
  await expect(name).toHaveValue("Cover for the report");
});
