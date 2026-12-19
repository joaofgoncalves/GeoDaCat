import { defineConfig } from "@playwright/test";

const PORT = 8791;

export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 60_000,
  reporter: "list",
  use: {
    actionTimeout: 8_000,
    baseURL: `http://127.0.0.1:${PORT}`,
    channel: "msedge", // part of Windows, so no browser has to be downloaded
    viewport: { width: 1400, height: 900 },
    trace: "retain-on-failure",
  },
  webServer: {
    command: `python scripts/e2e_server.py build/e2e ${PORT}`,
    cwd: "..",
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
  },
});
