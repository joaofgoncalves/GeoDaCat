import { expect } from "@playwright/test";
import { check, openWithData, test, unfold } from "./helpers";

test("dataset actions wait for the selected dataset", async ({ page, server }) => {
  await openWithData(page, server);
  await page.getByRole("option", { name: /Land_cover_2018/ }).click();
  const make = page.getByRole("button", { name: "Make a map" });
  const inspect = page.getByRole("button", { name: "Look closer" });
  await expect(make).toBeVisible();
  let release = () => {};
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/datasets/*", async (route) => {
    await wait;
    await route.continue();
  });
  try {
    await page.getByRole("option", { name: /^Raster DTM_25m_2021/ }).click();
    await expect(make).toBeHidden();
    await expect(inspect).toBeHidden();
  } finally {
    release();
  }
  await expect(page.getByRole("heading", { name: /DTM_25m_2021/ })).toBeVisible();
  await expect(make).toBeVisible();
  await expect(inspect).toBeVisible();
});

test("a map is made from a dataset, changed, and exported", async ({ page, server }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openWithData(page, server);
  await page.getByRole("option", { name: /^Raster DTM_25m_2021/ }).click();
  await page.getByRole("button", { name: "Make a map" }).click();

  const view = page.getByRole("region", { name: /^Page of/ });
  await expect(view.locator(".page-frame img")).toBeVisible({ timeout: 30_000 });
  await expect(view.getByRole("button", { name: "Scale bar" })).toBeVisible();
  await check(page, "the composer");

  // Another layer, from the catalogue.
  await page.getByRole("button", { name: "Add layer" }).click();
  await page.getByLabel("Search the catalogue").fill("Parcels");
  await page.getByRole("checkbox", { name: /Parcels/ }).check();
  await page.getByRole("button", { name: "Add 1 layer" }).click();
  await expect(page.getByRole("button", { name: "Move Parcels down" })).toBeEnabled();

  const parcels = page.locator(".layer-row .layer-name").filter({ hasText: "Parcels" });
  await parcels.press("Alt+ArrowDown");
  await expect(page.locator(".layer-row .layer-name").first()).toHaveText("DTM_25m_2021");
  await parcels.press("Alt+ArrowUp");
  await parcels.click();
  await page.getByRole("checkbox", { name: "Lock layer" }).check();
  await expect(page.getByRole("button", { name: "Move Parcels down" })).toBeDisabled();
  await page.getByRole("checkbox", { name: "Lock layer" }).uncheck();

  // The title, by mouse and by keyboard, and back again.
  await view.getByRole("button", { name: "Title" }).click();
  await page.getByLabel("Text", { exact: true }).fill("Relief and parcels");
  await expect(page.getByRole("button", { name: "Relief and parcels" })).toBeVisible();
  await view.getByRole("button", { name: "Title" }).press("ArrowRight");
  await expect(page.getByLabel("Across (mm)")).toHaveValue("1");
  await page.getByTitle("Undo (Ctrl+Z)").click(); // a notice may offer an undo of its own
  await expect(page.getByLabel("Across (mm)")).toHaveValue("0");
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();

  // The map moves with the keys and zooms by round scales.
  const map = view.getByRole("button", { name: /^Map\./ });
  await map.click();
  const scale = page.getByLabel("Scale", { exact: true });
  const before = await scale.inputValue();
  await map.press("-");
  await expect(scale).not.toHaveValue(before);
  await map.press("ArrowLeft");
  const lockedScale = await scale.inputValue();
  await unfold(page, "More");
  await page.getByLabel("Lock zoom").check();
  await page.getByLabel("Lock centre").check();
  await map.hover();
  await page.mouse.wheel(0, 200);
  await map.press("-");
  await expect(scale).toHaveValue(lockedScale);
  await expect(scale).toBeDisabled();
  await page.getByLabel("Lock position and size").check();
  await expect(page.getByRole("button", { name: "Resize selection" })).toHaveCount(0);
  await check(page, "locked map");
  await page.getByRole("radio", { name: "Streets", exact: true }).check();
  await expect(page.getByRole("button", { name: "Allow online basemaps" })).toBeVisible();
  await expect(view.getByRole("button", { name: "Basemap credits" })).toBeVisible();
  await page.getByRole("radio", { name: "Outline (offline)" }).check();
  await view.getByRole("button", { name: "Title", exact: true }).click();
  await page.getByLabel("Size (pt)", { exact: true }).fill("5");
  await page.getByLabel("Size (pt)", { exact: true }).blur();
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: /Text smaller than 6 pt/ })
    .first()
    .click();
  await expect(page.getByLabel("Text", { exact: true })).toHaveValue("Relief and parcels");
  await page.getByLabel("Size (pt)", { exact: true }).fill("14");
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();

  await page.getByRole("button", { name: "Export", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Export", exact: true }).click();
  await expect(dialog.getByRole("link", { name: "Save the file" })).toBeVisible({
    timeout: 60_000,
  });
  await check(page, "the export");
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "Back to the maps" }).click();
  await expect(page.getByRole("button", { name: /^DTM_25m_2021/ })).toBeVisible();
  await check(page, "the list of maps");
});

test("the composer is as easy to read in the dark look", async ({ page, server }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openWithData(page, server);
  await page.getByRole("button", { name: "More", exact: true }).click();
  await page.getByRole("menuitemradio", { name: "Dark" }).click();
  await page.getByRole("button", { name: "Maps", exact: true }).click();
  await page.getByRole("button", { name: "New map" }).click();
  await expect(page.getByRole("region", { name: /^Page of/ })).toBeVisible();
  await expect(page.getByText("No layers yet.")).toBeVisible();
  await check(page, "the dark composer");
});

for (const dark of [false, true]) {
  test(`style parcels, label them and edit a legend ${dark ? "in the dark" : "in the light"}`, async ({
    page,
    server,
  }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await openWithData(page, server);
    if (dark) {
      await page.getByRole("button", { name: "More", exact: true }).click();
      await page.getByRole("menuitemradio", { name: "Dark" }).click();
    }
    await page.getByRole("option", { name: /^Raster DTM_25m_2021/ }).click();
    await page.getByRole("button", { name: "Make a map" }).click();
    await page.locator(".layer-name").first().click();
    await expect(page.getByRole("combobox", { name: "Look", exact: true })).toHaveValue("relief");
    await page.getByRole("button", { name: /^Colours/ }).click();
    await expect(page.locator(".ramp-options img").first()).toBeVisible();
    await check(page, "palette samples");
    await page.locator(".ramp-options button").filter({ hasText: "viridis" }).press("Enter");
    await page.getByLabel("Reverse colours").check();
    await page.getByRole("button", { name: "Add layer" }).click();
    await page.getByLabel("Search the catalogue").fill("Parcels");
    await page.getByRole("checkbox", { name: /Parcels/ }).check();
    await page.getByRole("button", { name: "Add 1 layer" }).click();
    await page.locator(".layer-name").filter({ hasText: "Parcels" }).click();
    await page.getByRole("combobox", { name: "Colour by", exact: true }).selectOption("categories");
    await page.getByRole("combobox", { name: "Column", exact: true }).selectOption("class");
    await expect(page.getByRole("combobox", { name: "Column", exact: true })).toHaveValue("class");
    await page.getByText("Classes (4)", { exact: true }).click();
    await page.getByLabel("Rename 0", { exact: true }).fill("Orchard");
    await page.getByLabel("Show 1", { exact: true }).uncheck();
    await page.locator("summary").filter({ hasText: "Labels" }).click();
    await page.getByRole("combobox", { name: "Label from", exact: true }).selectOption("name");
    await expect(page.getByText(/labels? left out/)).toBeVisible();
    await check(page, "parcel classes and labels");
    await page.locator(".add-element").selectOption("legend");
    await expect(page.getByLabel("Rename Orchard")).toBeVisible();
    await page.getByLabel("Rename Orchard").fill("Fruit trees");
    await page.getByLabel("Vertical ramps").check();
    await expect(
      page
        .getByRole("region", { name: /Page of/ })
        .getByRole("button", { name: "Legend", pressed: true }),
    ).toBeVisible();
    await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();
    await check(page, "legend entries");
    await page.screenshot({ path: `${server.work}/styles-window.png` });
    const format = dark ? "png" : "pdf";
    await page.getByRole("button", { name: "Export", exact: true }).click();
    const dialog = page.getByRole("dialog");
    if (dark) await dialog.getByRole("radio", { name: /PNG/ }).check();
    await dialog.getByRole("combobox", { name: /^Resolution/ }).selectOption("custom");
    await dialog.getByRole("spinbutton").fill("135");
    await expect(dialog.getByText(/pixels at this resolution/)).toBeVisible();
    await check(page, "export settings");
    await dialog.getByRole("combobox", { name: /^Resolution/ }).selectOption("150");
    await dialog.getByRole("button", { name: "Export", exact: true }).click();
    const file = dialog.getByRole("link", { name: "Save the file" });
    await expect(file).toBeVisible();
    const download = page.waitForEvent("download");
    await file.click();
    await (await download).saveAs(`${server.work}/styles.${format}`);
    if (dark) {
      // Verify the exact data handed to the browser without changing the system clipboard.
      await page.evaluate(() =>
        Object.defineProperty(navigator, "clipboard", {
          value: {
            write: async (items: ClipboardItem[]) => {
              const png = await items[0]?.getType("image/png");
              if (!png || png.size < 1000) throw Error();
            },
          },
        }),
      );
      await dialog.getByRole("button", { name: "Copy image" }).click();
      await expect(dialog.getByText("Copied.", { exact: true })).toBeVisible();
    }
    await page.keyboard.press("Escape");
    await page.reload();
    await page.locator(".layer-name").filter({ hasText: "Parcels" }).click();
    await expect(page.getByRole("combobox", { name: "Colour by", exact: true })).toHaveValue(
      "categories",
    );
    await page.getByRole("combobox", { name: "Colour by", exact: true }).selectOption("steps");
    await expect(page.getByRole("combobox", { name: "Method", exact: true })).toHaveValue(
      "natural",
    );
    await page.getByRole("combobox", { name: "Method", exact: true }).selectOption("quantiles");
    await expect(page.getByRole("combobox", { name: "Method", exact: true })).toHaveValue(
      "quantiles",
    );
  });
}

test("a 175 mm comparison with a locator and two dates", async ({ page, server }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openWithData(page, server);
  await page.getByRole("option", { name: /Land_cover_2018/ }).click();
  await page.getByRole("button", { name: "Make a map" }).click();
  await page.getByRole("button", { name: "Add layer" }).click();
  await page.getByLabel("Search the catalogue").fill("Orthophoto");
  await page.getByRole("checkbox", { name: /Orthophoto_2023/ }).check();
  await page.getByRole("button", { name: "Add 1 layer" }).click();
  await expect(page.getByRole("button", { name: "Move Orthophoto_2023 down" })).toBeEnabled();
  await page.getByRole("button", { name: "Move Orthophoto_2023 down" }).click();
  await page.getByRole("button", { name: "Page", exact: true }).click();
  await page.getByRole("combobox", { name: "Size", exact: true }).selectOption("Figure 175");
  await page.getByLabel("Font", { exact: true }).selectOption("IBM Plex Sans Condensed");
  await page.getByLabel("Page template").selectOption("two");
  const view = page.getByRole("region", { name: /^Page of/ });
  const a = view.getByRole("button", { name: "Map a", exact: true });
  const b = view.getByRole("button", { name: "Map b", exact: true });
  await b.click();
  await unfold(page, "Small maps and label");
  await unfold(page, "More");
  await expect(page.getByLabel("Link centre and zoom to first map")).toBeChecked();
  await expect(page.getByRole("checkbox", { name: "Orthophoto_2023" })).toBeChecked();
  await expect(page.getByRole("checkbox", { name: "Land_cover_2018" })).not.toBeChecked();
  await page.getByLabel("Link centre and zoom to first map").uncheck();
  await page.getByLabel("Lock zoom").check();
  const scale = page.getByLabel("Scale", { exact: true });
  const fixed = await scale.inputValue();
  await a.click();
  await a.press("-");
  await expect(scale).not.toHaveValue(fixed);
  await b.click();
  await expect(scale).toHaveValue(fixed);
  await unfold(page, "Small maps and label");
  await unfold(page, "More");
  await page.getByLabel("Lock zoom").uncheck();
  await page.getByLabel("Link centre and zoom to first map").check();
  await page.getByLabel("Coordinate grid").check();
  await page.getByLabel("Grid marks").selectOption("crosses");
  await expect(view.locator(".coordinate-grid")).toHaveCount(1);
  await page.getByLabel("Panel label").fill("b · 2023");
  await page.getByRole("button", { name: "Fit to layers" }).click();
  await a.click();
  await expect(page.getByRole("checkbox", { name: "Land_cover_2018" })).toBeChecked();
  await page.getByLabel("Coordinate grid").check();
  await page.getByLabel("Grid marks").selectOption("ticks");
  await expect(view.locator(".coordinate-grid")).toHaveCount(2);
  await unfold(page, "Small maps and label");
  await page.getByLabel("Panel label").fill("a · 2018");
  await page.getByRole("button", { name: "Add locator" }).click();
  await expect(page.getByLabel("Show in locator")).toHaveValue("country");
  await expect(view.locator(".page-frame img")).toHaveCount(3);
  await view.getByRole("button", { name: "Title", exact: true }).click();
  await page.getByLabel("Text", { exact: true }).fill("Land cover and aerial imagery");
  await page.getByRole("button", { name: "Page", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();
  await check(page, "comparison with locator");
  await page.screenshot({ path: `${server.work}/comparison.png` });
  await page.getByRole("button", { name: "Export", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Export", exact: true }).click();
  const link = dialog.getByRole("link", { name: "Save the file" });
  await expect(link).toBeVisible({ timeout: 45_000 }); // other tests draw at the same time
  const download = page.waitForEvent("download");
  await link.click();
  await (await download).saveAs(`${server.work}/comparison.pdf`);
  await page.keyboard.press("Escape");
  const sizes = page.getByRole("combobox", { name: "Size", exact: true });
  await sizes.selectOption("A4");
  await sizes.selectOption("A3");
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();
  await expect(view.locator(".page-frame[aria-busy=true]")).toHaveCount(0);
  await page.screenshot({ path: `${server.work}/comparison-a3.png` });
  await page.reload();
  await expect(view.locator(".page-frame img")).toHaveCount(3);
  await expect(sizes).toHaveValue("A3");
  await expect(view.locator(".coordinate-grid")).toHaveCount(2);
});

for (const dark of [false, true]) {
  test(`QGIS style, templates, notes and series in the ${dark ? "dark" : "light"} look`, async ({
    page,
    server,
  }) => {
    await openWithData(page, server);
    if (dark) {
      await page.getByRole("button", { name: "More", exact: true }).click();
      await page.getByRole("menuitemradio", { name: "Dark" }).click();
    }
    await page
      .getByRole("option", { name: /Parcels/ })
      .first()
      .click();
    await page.getByRole("button", { name: "Make a map" }).click();
    await page.locator(".layer-row .layer-name").first().click();
    await unfold(page, "More");
    await page.getByLabel("Choose a QGIS style").setInputFiles({
      name: "style.qml",
      mimeType: "application/xml",
      buffer: Buffer.from(
        '<qgis><renderer-v2 type="singleSymbol"><symbols><symbol><layer class="SimpleFill"/></symbol></symbols></renderer-v2></qgis>',
      ),
    });
    await expect(page.getByText("QGIS style applied.")).toBeVisible();
    await page.getByRole("button", { name: "Remember style for this dataset" }).click();
    await page.getByRole("button", { name: "Forget remembered style" }).click();
    await expect(
      page.getByRole("button", { name: "Remember style for this dataset" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Page", exact: true }).click();
    await page.getByText("My templates", { exact: true }).first().click();
    await page.getByLabel("New template name").fill("Field work");
    await page.getByRole("button", { name: "Save template", exact: true }).click();
    await page
      .getByRole("combobox", { name: "Saved template", exact: true })
      .selectOption({ label: "Field work" });
    await page.getByRole("button", { name: "Apply saved template" }).click();
    await expect(page.getByText("Template applied.")).toBeVisible();
    await check(page, "personal layouts");
    await page.getByRole("button", { name: "Delete template" }).click();
    await expect(page.getByText("Template deleted.")).toBeVisible();
    const map = page.locator(".page-frame").first();
    await map.click();
    await page.getByText("Notes on the map", { exact: true }).first().click();
    await page.getByLabel("Shape to add").selectOption("text");
    await page.getByRole("button", { name: "Add note" }).click();
    await page.getByLabel("Note text").fill("Test note");
    const lon = page.getByLabel("Longitude", { exact: true }).first();
    const before = await lon.inputValue();
    await page.getByRole("button", { name: "Pick start on map" }).click();
    await map.click({ position: { x: 50, y: 50 } });
    await expect(lon).not.toHaveValue(before);
    await check(page, "map notes");

    await page.getByRole("button", { name: "Export", exact: true }).click();
    const dialog = page.getByRole("dialog").last();
    await dialog.getByLabel("One page per shape in").selectOption({ index: 1 });
    await dialog.getByLabel("Keep the current scale").check();
    await dialog.getByLabel("Fade other shapes").check();
    await expect(dialog.getByLabel("Value for {series}")).toBeVisible();
    await check(page, "map series");
  });
}

for (const dark of [false, true]) {
  test(`composer panels and map help in the ${dark ? "dark" : "light"} look`, async ({
    page,
    server,
  }) => {
    await openWithData(page, server);
    const button = (name: string) => page.getByRole("button", { name, exact: true });
    if (dark) {
      await button("More").click();
      await page.getByRole("menuitemradio", { name: "Dark" }).click();
    }
    await button("Maps").click();
    await button("Map help").click();
    const guide = page.getByRole("region", { name: "Map help" });
    const topic = guide.getByRole("combobox");
    await topic.selectOption({ label: "Add a locator inset" });
    await expect(guide).toContainText("choose Locator inset");
    await button("New map").click();
    await expect(page.getByRole("region", { name: /^Page of/ })).toBeVisible(); // not the list's
    await button("Map help").click();
    await expect(topic).toHaveValue("Add a locator inset");
    await button("Add layer").click();
    await page.getByLabel("Search the catalogue").fill("Parcels");
    await page.getByRole("checkbox", { name: /Parcels/ }).check();
    await button("Add 1 layer").click();
    const layers = page.getByRole("complementary", { name: "Layers" });
    const settings = page.getByRole("complementary", { name: "Settings" });
    const left = page.getByRole("separator", { name: "Resize layers panel" });
    const right = page.getByRole("separator", { name: "Resize settings panel" });
    const widths = async () =>
      page.locator(".composer-side").evaluateAll((els) => els.map((el) => el.clientWidth));
    const overflow = async () =>
      page
        .locator(".composer-side")
        .evaluateAll((els) => els.map((el) => el.scrollWidth - el.clientWidth));
    await layers.locator(".layer-row .layer-name").first().click();
    const name = "Agricultural_parcels_land_use_and_land_cover_2026";
    await settings.getByRole("textbox", { name: "Name", exact: true }).fill(name);
    await topic.selectOption({ label: "Make a legend for selected layers" });
    await expect(guide).toContainText("Include in legend");
    await expect.poll(overflow).toEqual([0, 0]);
    const [a, b] = await widths();
    const box = await left.boundingBox();
    if (!box) throw Error("Missing grip");
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + 85, box.y + box.height / 2, { steps: 6 });
    await page.mouse.up();
    await expect.poll(async () => (await widths())[0]).toBeGreaterThan(a ?? 0);
    await right.press("ArrowLeft");
    await expect.poll(async () => (await widths())[1]).toBeGreaterThan(b ?? 0);
    await left.press("Home");
    await right.press("End");
    await expect.poll(overflow).toEqual([0, 0]);
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth))
      .toBe(0);
    await expect(layers.locator(".layer-row .name")).toHaveCSS("white-space", "normal");
    await check(page, "map help and panel dividers");
    await layers.locator(".add-element").selectOption("legend");
    await expect(settings.getByLabel(`Rename ${name}`)).toBeVisible();
    await expect.poll(overflow).toEqual([0, 0]);
    await topic.selectOption({ label: "Add a detail inset" });
    await layers.getByRole("button", { name: "Map", exact: true }).click();
    await button("Fit to layers").click();
    await unfold(page, "Small maps and label");
    await settings.getByRole("button", { name: "Add detail" }).click();
    await expect(layers.getByRole("button", { name: "Detail inset" })).toBeVisible();
    await expect.poll(overflow).toEqual([0, 0]);
    await settings.getByRole("button", { name: "Remove inset" }).click();
    await left.press("ArrowRight");
    await right.press("ArrowLeft");
    await left.dblclick();
    await right.dblclick();
    await expect.poll(widths).toEqual([a, b]);
    await left.press("ArrowRight");
    await right.press("ArrowLeft");
    const saved = await widths();
    await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();
    await button("Back to the maps").click();
    await page.locator(".map-card-open").first().click();
    await expect.poll(widths).toEqual(saved);
    await button("Map help").click();
    await topic.selectOption({ label: "Write a caption" });
    await expect(guide).toContainText("White background");
    await layers.locator(".add-element").selectOption("text");
    await expect(settings.locator("textarea")).toBeVisible();
    await page.setViewportSize({ width: 800, height: 780 });
    await expect(left).toHaveAttribute("aria-orientation", "horizontal");
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth))
      .toBe(0);
    await expect.poll(overflow).toEqual([0, 0]);
    await topic.press("Escape");
    await expect(guide).toBeHidden();
    await expect(button("Map help")).toBeFocused();
  });
}
