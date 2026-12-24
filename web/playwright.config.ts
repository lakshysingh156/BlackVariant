import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  // Single worker: parallel pages contend on the dev server's on-demand module
  // transforms, which stalls cold lazy-route chunks and pointer hit-testing.
  workers: 1,
  retries: 0,
  // Dev-mode Vite transforms lazy route chunks on demand; cold chunks can take
  // several seconds on a loaded runner, so allow more headroom for assertions.
  expect: { timeout: 15_000 },
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:5173",
    viewport: { width: 1280, height: 900 },
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        // Optional local escape hatch when the bundled browser cannot be
        // downloaded: PW_CHANNEL=msedge uses the system Edge install.
        channel: process.env.PW_CHANNEL,
      },
    },
  ],
  webServer: {
    command: "npm run dev -- --host 127.0.0.1",
    url: "http://127.0.0.1:5173",
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
});
