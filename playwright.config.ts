import { defineConfig } from "@playwright/test";

// The web port can be overridden so the end-to-end suite never collides with
// a development server that is already running on the default port.
const webPort = Number(process.env.PLAYWRIGHT_WEB_PORT ?? 3000);
const baseURL = `http://localhost:${webPort}`;

export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 30_000,
  use: {
    baseURL
  },
  webServer: {
    command: "npm --prefix apps/web run dev",
    url: baseURL,
    timeout: 120_000,
    reuseExistingServer: true,
    env: { PORT: String(webPort) }
  }
});
