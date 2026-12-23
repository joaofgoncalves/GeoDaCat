import { expect } from "@playwright/test";
import { chooseLook, openWithData, test } from "./helpers";

interface Said {
  bar?: { back: string; text: string; height: number };
  ground?: string;
}

test("in a window of our own the toolbar is the bar of the window", async ({
  page,
  server,
  browserName,
}) => {
  test.skip(browserName === "firefox", "Our window borrows from Edge");
  // What the launcher puts into the page, see native/internal/window.
  await page.addInitScript(() => {
    const listeners = new Set<(event: { data: string }) => void>();
    const said: string[] = [];
    Object.assign(window, {
      said,
      tell: (data: string) => {
        for (const listener of listeners) listener({ data });
      },
    });
    const page = window as { chrome?: object };
    page.chrome = Object.assign(page.chrome ?? {}, {
      webview: {
        postMessage: (text: string) => said.push(text),
        addEventListener: (_: string, run: (event: { data: string }) => void) => listeners.add(run),
        removeEventListener: (_: string, run: (event: { data: string }) => void) =>
          listeners.delete(run),
      },
    });
  });
  const latest = () =>
    page.evaluate(() =>
      JSON.parse((window as unknown as { said: string[] }).said.at(-1) ?? "{}"),
    ) as Promise<Said>;
  await openWithData(page, server);
  await page.evaluate(() => {
    (window as unknown as { tell: (text: string) => void }).tell('{"buttons":138}');
  });

  // Nothing of ours lies under the buttons of the window.
  const menu = page.getByRole("button", { name: "Menu", exact: true });
  const width = page.viewportSize()?.width ?? 0;
  await expect(async () => {
    const box = await menu.boundingBox();
    expect((box?.x ?? width) + (box?.width ?? 0)).toBeLessThanOrEqual(width - 138);
  }).toPass();
  expect(await latest()).toMatchObject({ bar: { back: "#ffffff", height: 43 }, ground: "#eef1f4" });

  // An empty place moves the window, a button does not.
  const region = (selector: string) =>
    page
      .locator(selector)
      .first()
      .evaluate((node) => getComputedStyle(node).getPropertyValue("-webkit-app-region"));
  expect(await region(".command-bar")).toBe("drag");
  expect(await region(".command-bar button.icon-button")).toBe("no-drag");
  expect(await region(".command-bar .search")).toBe("no-drag");

  // A dialog dims the page, so the buttons are dimmed too.
  await page.keyboard.press("F1");
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect.poll(async () => (await latest()).bar?.back).toBe("#afb3b7");
  await page.keyboard.press("Escape");
  await expect.poll(async () => (await latest()).bar?.back).toBe("#ffffff");
  await chooseLook(page, "Dark");
  await expect.poll(async () => (await latest()).ground).toBe("#12181e");
});
