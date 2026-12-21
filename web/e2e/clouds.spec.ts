import { expect } from "@playwright/test";
import { addFolder, check, openWithData, test } from "./helpers";

test("a point cloud is shown whole and in several looks", async ({ page, server }) => {
  await openWithData(page, server);
  await addFolder(page, `${server.work}/Clouds`);
  await expect(page.getByText("10 datasets")).toBeVisible();
  await expect(page.getByText("Up to date")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("option", { name: /Survey_2024/ }).click();
  const details = page.locator(".details");
  const picture = details.getByRole("img", { name: "Preview of Survey_2024" });
  await expect(picture).toBeVisible();
  // Nearly every pixel within the frame is covered, although the file is stored in blocks.
  const covered = () =>
    picture.evaluate((image: HTMLImageElement) => {
      const canvas = document.createElement("canvas");
      [canvas.width, canvas.height] = [image.naturalWidth, image.naturalHeight];
      const pen = canvas.getContext("2d");
      if (!pen || !image.naturalWidth) return 0;
      pen.drawImage(image, 0, 0);
      const { data } = pen.getImageData(0, 0, canvas.width, canvas.height);
      return data.filter((value, i) => i % 4 === 3 && value > 0).length / (data.length / 4);
    });
  await expect.poll(covered).toBeGreaterThan(0.78);

  const looks = details.getByRole("group", { name: "How the points are shown" });
  await expect(looks.getByRole("button", { name: "Colours" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await looks.getByRole("button", { name: "Heights" }).click();
  await expect(details.getByText("Drawing…")).toBeHidden({ timeout: 20_000 });
  await expect(details.locator(".height-ramp")).toBeVisible();
  await looks.getByRole("button", { name: "Classes" }).click();
  await expect(details.getByText("Drawing…")).toBeHidden({ timeout: 20_000 });
  await expect(details.locator(".classes li").first()).toContainText("ground");
  await check(page, "a point cloud");

  // The large picture and the export show the same look.
  const large = page.waitForRequest(/preview\?.*look=classes.*large=true/);
  await picture.click();
  await large;
  await page.keyboard.press("Escape");
  await details.getByRole("button", { name: "Export" }).click();
  const draft = page.waitForRequest(/image\?.*look=classes.*draft=true/);
  await page.getByRole("menuitem", { name: /Picture|Image/ }).click();
  await draft;
  await page.keyboard.press("Escape");

  await page.getByRole("option", { name: /Meeting_room/ }).click();
  await expect(details.getByText(/without its ceiling/)).toBeVisible();
});

test("a guessed theme says so, and a word teaches a better one", async ({ page, server }) => {
  await openWithData(page, server);
  // Not opened by a click: the header explains how themes are found.
  const filters = page.locator(".filters");
  await filters.getByRole("button", { name: "How themes are found" }).hover();
  await expect(page.getByText(/guesses most themes/)).toBeVisible();
  await check(page, "a hint");
  await page.mouse.move(700, 400);
  await expect(page.getByText(/guesses most themes/)).toBeHidden();

  await page.getByRole("option", { name: /Parcels/ }).click();
  const details = page.locator(".details");
  const mark = details.getByRole("button", { name: "About this theme" });
  await mark.focus();
  await page.keyboard.press("Enter");
  const hint = page.getByRole("dialog", { name: "About this theme" });
  await expect(hint).toContainText("This theme is a guess.");
  await expect(hint).toContainText("“parcels” in the name");
  await hint.getByRole("button", { name: "Choose a theme…" }).click();
  const dialog = page.getByRole("dialog", { name: /Describe/ });
  await dialog.getByLabel("Theme").selectOption("Boundaries");
  await dialog.getByRole("checkbox", { name: /parcels/ }).check();
  await check(page, "teaching a word");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("“parcels” now stands for Boundaries.")).toBeVisible();
  await expect(details.getByText("Boundaries, by you")).toBeVisible();

  await filters.getByRole("button", { name: "Themes and words…" }).click();
  const words = page.getByRole("dialog", { name: "Themes and words" });
  await expect(words.getByText("parcels → Boundaries")).toBeVisible();
  await words.getByText("Transport", { exact: true }).click();
  await expect(words.getByText(/road…|roads/).first()).toBeVisible();
  await check(page, "themes and words");
  await words.getByRole("button", { name: "Remove the word parcels" }).click();
  await expect(words.getByText("None yet.")).toBeVisible();
  await page.keyboard.press("Escape");
  // As it was, for the tests that follow on this server.
  await details.getByRole("button", { name: "Edit" }).click();
  await dialog.getByLabel("Theme").selectOption({ index: 0 });
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(details.getByText("Boundaries, by you")).toBeHidden();
});
