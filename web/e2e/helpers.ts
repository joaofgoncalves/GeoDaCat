import { execFileSync, spawn } from "node:child_process";
import { resolve } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";

const FIREFOX = process.env.GEODACAT_BROWSER === "firefox"; // may run beside the others
const FIRST_PORT = FIREFOX ? 8811 : 8791;
export const onWindows = process.platform === "win32";
/** Milliseconds by which every answer comes late, to find what works only on a fast computer. */
const LATE = Number(process.env.GEODACAT_SLOW ?? 0);

interface Server {
  url: string;
  work: string;
  demo: string;
}

/** Playwright reuses workers between files. Give tests that rename data a separate worker. */
export const test = base.extend<object, { server: Server; catalogue: "shared" | "moves" }>({
  catalogue: ["shared", { scope: "worker", option: true }],
  server: [
    async ({ catalogue }, use, { parallelIndex }) => {
      const port = FIRST_PORT + parallelIndex;
      const url = `http://127.0.0.1:${port}`;
      const name = `${parallelIndex}${catalogue === "moves" ? "-moves" : ""}${FIREFOX ? "-firefox" : ""}`;
      const work = resolve(`../build/e2e-${name}`);
      const arguments_ = ["scripts/e2e_server.py", work, String(port)];
      const process_ = spawn("python", arguments_, {
        cwd: "..",
        stdio: "ignore",
        detached: !onWindows, // a group of its own, which can be ended as one
      });
      try {
        await expect(async () => {
          expect(process_.exitCode, "the server ended").toBeNull();
          expect((await fetch(`${url}/api/health`)).ok).toBe(true);
        }).toPass({ timeout: 60_000, intervals: [100] });
        await use({ url, work, demo: resolve(work, "Câmara") });
      } finally {
        // With its readers, which are processes of their own.
        try {
          if (process_.exitCode === null && onWindows)
            execFileSync("taskkill", ["/pid", String(process_.pid), "/t", "/f"], {
              stdio: "ignore",
            });
          else if (process_.exitCode === null && process_.pid) process.kill(-process_.pid);
        } catch {
          // It also complains when one of them ended by itself. The server must be gone, though.
          await expect.poll(() => process_.exitCode ?? process_.signalCode).not.toBeNull();
        }
      }
    },
    { scope: "worker", timeout: 70_000 },
  ],
  baseURL: async ({ server }, use) => use(server.url),
  /** What the page may load and run is limited (`POLICY` in `api/security.py`). */
  page: async ({ page }, use) => {
    const blocked: string[] = [];
    page.on("console", (message) => {
      if (message.text().includes("Content Security Policy")) blocked.push(message.text());
    });
    if (LATE > 0)
      await page.route("**/api/**", async (route) => {
        await new Promise((resolve) => setTimeout(resolve, LATE));
        await route.fallback().catch(() => {}); // the page may be gone by now
      });
    await use(page);
    expect(blocked, "something the page needs is blocked").toEqual([]);
  },
});

/** The first folder has a button on the first page, the others an entry in the menu. */
export async function askForFolder(page: Page) {
  await page.getByRole("button", { name: /^(Add$|A folder)/ }).click();
  const entry = page.getByRole("menuitem", { name: /^Folder/ });
  const field = page.getByLabel("Folder", { exact: true });
  await expect(entry.or(field)).toBeVisible();
  if (await entry.isVisible()) await entry.click();
}

export async function addFolder(page: Page, folder: string) {
  await askForFolder(page);
  await page.getByLabel("Folder", { exact: true }).fill(folder);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toBeHidden();
}

/** Removes the folders that a test file added which ran before on this server. */
export async function clearOthers(page: Page, server: Server) {
  const sources = await (await page.request.get("/api/sources")).json();
  for (const source of sources as { id: number; path: string }[]) {
    if (source.path !== server.demo) await page.request.delete(`/api/sources/${source.id}`);
  }
}

/** Opens the interface with the demo data in it, whichever test ran before. */
/** Readers give way to other programs, so on a busy computer a scan can take much longer. */
export const scanned = (page: Page) =>
  expect(page.getByText("Up to date")).toBeVisible({ timeout: 90_000 });

export async function openWithData(page: Page, server: Server) {
  await page.route(/^https:/, (route) => route.abort()); // works without internet
  await clearOthers(page, server);
  await page.goto("/");
  const welcome = page.getByText("Where shall GeoDaCat look first?");
  await expect(welcome.or(page.getByText("8 datasets"))).toBeVisible();
  if (await welcome.isVisible()) await addFolder(page, server.demo);
  await scanned(page);
  await expect(page.getByText("8 datasets")).toBeVisible();
}

/** Opens a fold of the settings of a map, unless it is open. */
export async function unfold(page: Page, name: string) {
  const fold = page
    .getByRole("complementary", { name: "Settings" })
    .locator("details")
    .filter({ has: page.locator("summary").getByText(name, { exact: true }) })
    .last();
  if ((await fold.getAttribute("open")) === null) await fold.locator("summary").first().click();
}

/** Contrast, names of controls, roles, headings: what a program can check by itself. */
export async function check(page: Page, where: string) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"])
    .exclude(".maplibregl-canvas-container") // drawn, and described beside it
    .analyze();
  const found = violations.map(
    (one) =>
      `${one.id}: ${one.help}\n   ${one.nodes.map((node) => node.html.slice(0, 160)).join("\n   ")}`,
  );
  expect(found.join("\n"), where).toBe("");
}

export async function openSettings(page: Page, name: string) {
  await page.getByRole("button", { name: "Menu", exact: true }).click();
  await page.getByRole("menuitem", { name: /^Settings…/ }).click();
  const settings = page.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("navigation").getByRole("button", { name, exact: true }).click();
}

export async function chooseLook(page: Page, name: "Light" | "Dark" | "As this computer") {
  await openSettings(page, "Appearance");
  await page.getByRole("radio", { name }).check({ force: true });
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Settings" })).toBeHidden();
}

/** Searches in the window that adds layers to a map, and ticks what is found. */
export async function pickLayer(page: Page, text: string, name: string | RegExp) {
  await page.getByLabel("Search the catalogue").fill(text);
  // The list moves until the answer is there, and a click may meet another place in it.
  await expect(page.locator(".pick-list")).toHaveAttribute("aria-busy", "false");
  await page.getByRole("checkbox", { name }).check();
}
