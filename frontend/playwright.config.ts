import { defineConfig } from "@playwright/test";

const baseURL = process.env.BASE_URL || "http://127.0.0.1:8000";
const hosted = process.env.HOSTED_DEMO === "1";

export default defineConfig({
  testDir: "./e2e",
  testMatch: hosted ? "**/hosted.spec.ts" : "**/demo.spec.ts",
  workers: 1,
  timeout: 45000,
  use: {
    baseURL,
    ignoreHTTPSErrors: hosted && new URL(baseURL).hostname === "127.0.0.1",
    viewport: { width: 1440, height: 1024 },
    launchOptions: { executablePath: process.env.CHROME_PATH },
  },
});
