import { defineConfig } from "@playwright/test";

// Edge is part of Windows, so no browser has to be downloaded there. On Linux:
// npx playwright install chromium firefox, and GEODACAT_BROWSER=firefox for the second.
const browser =
  process.env.GEODACAT_BROWSER ?? (process.platform === "win32" ? "msedge" : "chromium");

export default defineConfig({
  testDir: "e2e",
  // Each browser empties its folder first, and two may run at once.
  outputDir: browser === "firefox" ? "../build/browser-test-firefox" : "test-results",
  // One for each file. A build machine has too few processors for that.
  workers: process.env.CI ? 1 : 4,
  // Other checks run at the same time, and often other programs. Waiting costs nothing when all is well.
  expect: { timeout: 40_000 },
  timeout: 150_000,
  reporter: "list",
  use: {
    actionTimeout: 20_000,
    ...(browser === "msedge" ? { channel: browser } : {}),
    browserName: browser === "firefox" ? browser : "chromium",
    viewport: { width: 1400, height: 900 },
    trace: "retain-on-failure",
  },
});
