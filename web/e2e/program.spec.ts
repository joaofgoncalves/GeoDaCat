import { expect } from "@playwright/test";
import { check, openSettings, openWithData, test } from "./helpers";

/** What the launcher does, which these tests run without. */
test("the program is started with the desktop, and quit from the menu", async ({
  page,
  server,
}) => {
  let program = { can_quit: true, starts_at_sign_in: false, keeper: "keyring", protected: true };
  let stopped = false;
  let missed = 0;
  await page.route("**/api/program", (route) => {
    if (route.request().method() === "PATCH")
      program = { ...program, ...route.request().postDataJSON() };
    return route.fulfill({ json: program });
  });
  await page.route("**/api/program/quit", (route) => {
    stopped = true;
    return route.fulfill({ status: 204 });
  });
  await page.route("**/api/health", (route) => {
    if (!stopped) return route.continue();
    missed += 1;
    return route.abort();
  });
  await openWithData(page, server);

  await openSettings(page, "Start and quit");
  const settings = page.getByRole("dialog", { name: "Settings" });
  const start = settings.getByRole("checkbox", { name: /^Start GeoDaCat when I sign in/ });
  await expect(start).not.toBeChecked();
  await start.click();
  await expect(start).toBeChecked();
  await check(page, "starting and quitting");
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "Menu", exact: true }).click();
  await page.getByRole("menuitem", { name: "Quit GeoDaCat" }).click();
  await expect(page.getByRole("heading", { name: "GeoDaCat has ended" })).toBeVisible();
  await check(page, "after quitting");
  await expect.poll(() => missed).toBeGreaterThan(0);
  stopped = false; // somebody started it again
  await expect(page.getByText("8 datasets")).toBeVisible();
});
