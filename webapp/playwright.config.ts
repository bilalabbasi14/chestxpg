// Playwright configuration for the end-to-end smoke test (decision 0013, design §5.4).
// Chromium only. The server is scripts/serve_e2e.py: a SIMULATED demo run in a temporary
// directory, served with the built frontend (run `npm run build` first) on localhost.
// PLAYWRIGHT_CHROMIUM_EXECUTABLE points at an installed Chromium or Chrome (CI's
// pre-installed browser, or a local one); without it, Playwright's own Chromium is used
// (`npx playwright install chromium`). Unit tests (Vitest) never start a browser.
import { defineConfig, devices } from "@playwright/test";

// The Node globals used here, typed without adding @types/node.
declare const process: { env: Record<string, string | undefined> };

const port = Number(process.env.E2E_PORT ?? 8799);
const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE;
const ci = process.env.CI !== undefined;

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  forbidOnly: ci,
  retries: ci ? 1 : 0,
  workers: 1,
  reporter: ci ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${String(port)}`,
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1600, height: 1000 },
        ...(executablePath === undefined || executablePath === ""
          ? {}
          : { launchOptions: { executablePath } }),
      },
    },
  ],
  webServer: {
    command: `uv run python ../scripts/serve_e2e.py --port ${String(port)}`,
    url: `http://127.0.0.1:${String(port)}/api/v1/meta`,
    reuseExistingServer: !ci,
    timeout: 120_000,
    stdout: "pipe",
    stderr: "pipe",
  },
});
