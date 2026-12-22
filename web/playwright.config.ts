import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  // One for each file. A build machine has too few processors for that.
  workers: process.env.CI ? 1 : 4,
  // Other checks run at the same time, and often other programs. Waiting costs nothing when all is well.
  expect: { timeout: 40_000 },
  timeout: 150_000,
  reporter: "list",
  use: {
    actionTimeout: 20_000,
    channel: "msedge", // part of Windows, so no browser has to be downloaded
    viewport: { width: 1400, height: 900 },
    trace: "retain-on-failure",
  },
});
