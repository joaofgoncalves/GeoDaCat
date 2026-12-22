import { expect, type Page } from "@playwright/test";
import { check, openWithData, test } from "./helpers";

/** The invented web services run beside the server of the test. */
const servicesOf = (server: string) => {
  const { port } = new URL(server);
  return `http://127.0.0.1:${Number(port) + 10}`;
};

const panel = (page: Page) => page.getByRole("region", { name: "Web services" });

async function add(page: Page, address: string, group = "") {
  await panel(page).getByRole("button", { name: "Add a web service" }).click();
  await page.getByLabel("Address", { exact: true }).fill(address);
  await page.getByRole("button", { name: "Look", exact: true }).click();
  await expect(page.getByLabel("Name", { exact: true })).toBeVisible();
  if (group) await page.getByLabel("Group", { exact: true }).fill(group);
}

async function menu(page: Page, service: string, item: string) {
  await panel(page)
    .getByRole("button", { name: `Actions for ${service}` })
    .click();
  await page.getByRole("menuitem", { name: item }).click();
}

test("a web service comes into the catalogue, onto the map and into a group", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  const services = panel(page);

  // Adding: one address, and the user picks the layers.
  await services.getByRole("button", { name: "Add a web service" }).click();
  await expect(page.getByText("ESA WorldCover")).toBeVisible();
  await check(page, "the dialog for web services");
  await page.keyboard.press("Escape");
  await add(page, `${servicesOf(server.url)}/wms`, "Land");
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue("Invented maps");
  await page.getByLabel("Search the layers").fill("forest");
  await expect(page.getByRole("checkbox", { name: /Roads/ })).toHaveCount(0);
  await page.getByLabel("Search the layers").fill("");
  await page.getByRole("checkbox", { name: /Roads/ }).uncheck();
  await check(page, "the layers of a new web service");
  await page.getByRole("button", { name: "Add 2 layers" }).click();

  // It has its place in the sidebar, under its group, and its layers are results.
  await expect(services.getByText("Land", { exact: true })).toBeVisible();
  await expect(page.getByRole("option", { name: /Land cover 2020/ })).toBeVisible();
  await services.getByRole("button", { name: "Show the layers of Invented maps" }).click();
  const eye = services.getByRole("button", { name: "Land cover 2020 on the map" });
  await expect(eye).toHaveAttribute("aria-pressed", "false");

  // On the map.
  await eye.click();
  const shown = page.getByRole("region", { name: "Web layers" });
  await expect(shown.getByRole("button", { name: "Land cover 2020", exact: true })).toBeVisible();
  await expect(eye).toHaveAttribute("aria-pressed", "true");
  await shown.getByRole("button", { name: "Settings of Land cover 2020" }).click();
  await shown.getByLabel("Opacity").fill("0.5");
  await expect(shown.getByRole("img", { name: "Legend of Land cover 2020" })).toBeVisible();
  await check(page, "a web layer on the map");

  // Its facts.
  await shown.getByRole("button", { name: "Land cover 2020", exact: true }).click();
  const details = page.getByRole("region", { name: "Details" });
  await expect(details.getByText("Office of Inventions").first()).toBeVisible();
  await expect(details.getByRole("button", { name: "Take off the map" })).toBeVisible();
  await expect(details.getByRole("button", { name: "Open folder" })).toHaveCount(0);

  // Editing: another name, and the layer that was left out.
  await menu(page, "Invented maps", "Edit and choose layers");
  await page.getByLabel("Name", { exact: true }).fill("Maps of the office");
  await page.getByRole("checkbox", { name: /Roads/ }).check();
  await check(page, "changing a web service");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(services.getByRole("button", { name: "Roads on the map" })).toBeVisible();

  // Another group, and a new name for it.
  await services.getByRole("button", { name: "Change the group Land" }).click();
  await page.getByLabel("Name of the group").fill("Nature");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(services.getByText("Nature", { exact: true })).toBeVisible();

  // The map keeps what lies on it, until the service goes.
  await page.reload();
  await expect(shown.getByRole("button", { name: "Land cover 2020", exact: true })).toBeVisible();
  await menu(page, "Maps of the office", "Remove");
  await page.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
  await expect(shown).toHaveCount(0);
  await expect(services.getByText("Maps of the office")).toHaveCount(0);
});

test("shapes of a service lie on the map, and an address twice is noticed", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  const services = panel(page);
  await add(page, `${servicesOf(server.url)}/wfs`);
  await page.getByRole("button", { name: "Add 1 layer" }).click();
  const layers = services.getByRole("button", { name: "Show the layers of Invented places" });
  await expect(layers).toBeVisible({ timeout: 30_000 }); // reading may take its turn behind others
  await layers.click();
  await services.getByRole("button", { name: "Wells on the map" }).click();
  await expect(services.getByRole("button", { name: "Wells on the map" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await services.getByRole("button", { name: "Add a web service" }).click();
  await page.getByLabel("Address", { exact: true }).fill(`${servicesOf(server.url)}/wfs`);
  await page.getByRole("button", { name: "Look", exact: true }).click();
  await expect(page.getByText(/is in the catalogue already/)).toBeVisible();
  await page.getByRole("button", { name: "Edit it" }).click();
  await expect(page.getByRole("heading", { name: "Edit Invented places" })).toBeVisible();
  await page.keyboard.press("Escape");

  await services.getByRole("button", { name: "Add a web service" }).click();
  await page.getByLabel("Address", { exact: true }).fill(`${servicesOf(server.url)}/page`);
  await page.getByRole("button", { name: "Look", exact: true }).click();
  await expect(page.getByRole("alert")).toBeVisible();
});

test("another computer sees web services but cannot change them", async ({ page, server }) => {
  await openWithData(page, server);
  await add(page, `${servicesOf(server.url)}/wmts`);
  await page.getByRole("button", { name: /^Add \d layers?$/ }).click();
  await expect(panel(page).getByText("Invented tiles")).toBeVisible();
  await page.evaluate(() =>
    fetch("/api/network", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ on: true }),
    }),
  );
  await page.goto(server.url.replace("127.0.0.1", "127.0.0.2"));
  await expect(panel(page).getByText("Invented tiles")).toBeVisible();
  await expect(panel(page).getByRole("button", { name: "Add a web service" })).toHaveCount(0);
});

test("the background of the map is chosen from pictures", async ({ page, server }) => {
  await openWithData(page, server);
  const open = () => page.getByRole("button", { name: "Background", exact: true }).click();
  await open();
  const cards = page.getByRole("dialog", { name: "Background" });
  await expect(cards.getByRole("radio")).toHaveCount(8);
  await cards.getByRole("radio", { name: "Satellite", exact: true }).check();
  await check(page, "the backgrounds");
  await page.reload();
  await open();
  await expect(cards.getByRole("radio", { name: "Satellite", exact: true })).toBeChecked();
  await cards.getByRole("radio", { name: "Offline" }).check();
  await page.keyboard.press("Escape");
  await expect(page.getByText("This background cannot be reached")).toHaveCount(0);
});

test("a layer may come while the map changes its background", async ({ page, server }) => {
  // The map takes on a new background with the next frame. Here that frame can be held back.
  await page.addInitScript(() => {
    const next = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (run) =>
      document.documentElement.dataset.slow ? window.setTimeout(() => next(run), 1500) : next(run);
  });
  await openWithData(page, server);
  await add(page, `${servicesOf(server.url)}/wmts`);
  await page.getByRole("button", { name: /^Add \d layers?$/ }).click();
  await panel(page).getByRole("button", { name: "Show the layers of Invented tiles" }).click();
  const eye = panel(page).getByRole("button", { name: / on the map$/ });
  await expect(eye.first()).toBeVisible();
  await page.getByRole("button", { name: "Background", exact: true }).click();
  await page.evaluate(() => {
    document.documentElement.dataset.slow = "yes";
  });
  await page.getByRole("radio", { name: "Offline" }).check();
  await page.keyboard.press("Escape");
  await eye.first().click();
  const shown = page.getByRole("region", { name: "Web layers" });
  await expect(shown).toBeVisible();
  await page.waitForTimeout(2000);
  await page.evaluate(() => {
    delete document.documentElement.dataset.slow;
  });
  await expect(page.locator(".map-canvas canvas")).toBeVisible();
  await expect(shown).toBeVisible();
});

test("web services can be read in the dark theme", async ({ page, server }) => {
  await page.addInitScript(() => localStorage.setItem("geodacat.theme", '"dark"'));
  await openWithData(page, server);
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await panel(page).getByRole("button", { name: "Add a web service" }).click();
  await expect(page.getByText("ESA WorldCover")).toBeVisible();
  await check(page, "the dialog for web services, dark");
  await page.keyboard.press("Escape");
  await add(page, `${servicesOf(server.url)}/wmts`, "Pictures");
  await check(page, "the layers of a new web service, dark");
  await page.getByRole("button", { name: /^Add \d layers?$/ }).click();
  await panel(page).getByRole("button", { name: "Show the layers of Invented tiles" }).click();
  await panel(page).getByRole("button", { name: "Daily picture on the map" }).click();
  const shown = page.getByRole("region", { name: "Web layers" });
  await shown.getByRole("button", { name: "Settings of Daily picture" }).click();
  await expect(shown.getByLabel("Date")).toBeVisible();
  await check(page, "a web layer on the map, dark");
  await page.getByRole("button", { name: "Background", exact: true }).click();
  await check(page, "the backgrounds, dark");
});

test("a finished map shows a web layer with another date and its legend", async ({
  page,
  server,
}) => {
  await openWithData(page, server);
  await add(page, `${servicesOf(server.url)}/wms`);
  await page.getByRole("button", { name: "Add 3 layers" }).click();
  await page.getByRole("option", { name: /Rain/ }).click();
  await page.getByRole("button", { name: "Make a map" }).click();
  const view = page.getByRole("region", { name: /^Page of/ });
  await expect(view.locator(".page-frame img")).toBeVisible({ timeout: 30_000 });
  await page.locator(".layer-row .layer-name", { hasText: "Rain" }).click();
  const settings = page.getByRole("complementary", { name: "Settings" });
  await expect(settings.getByText(/The web service draws this layer/)).toBeVisible();
  const drawn = page.waitForRequest(
    (request) =>
      request.url().endsWith("/api/maps/draw/frame") &&
      request.postData()?.includes('"time":"2024-02-29"') === true,
  );
  await settings.getByRole("button", { name: "Earlier" }).click();
  await drawn;
  await expect(settings.getByLabel("Date")).toHaveValue("2024-02-29");
  await check(page, "the settings of a web layer");

  await page.getByRole("button", { name: "Add layer" }).click();
  await page.getByLabel("Search the catalogue").fill("cover");
  await page.getByRole("checkbox", { name: /Land cover 2020/ }).check();
  await page.getByRole("button", { name: "Add 1 layer" }).click();
  await page.locator(".layer-row .layer-name", { hasText: "Land cover 2020" }).click();
  await settings.getByRole("button", { name: "Put this legend on the page" }).click();
  await expect(view.getByRole("button", { name: "Logo or picture" })).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();
});
