import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  // One for each file. A build machine has too few processors for that.
  workers: process.env.CI ? 1 : 3,
  expect: { timeout: 15_000 }, // other checks run at the same time
  timeout: 60_000,
  reporter: "list",
  use: {
    actionTimeout: 8_000,
    channel: "msedge", // part of Windows, so no browser has to be downloaded
    viewport: { width: 1400, height: 900 },
    trace: "retain-on-failure",
  },
});
