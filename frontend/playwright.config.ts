import { defineConfig } from "@playwright/test";

const baseURL = process.env.ROOTSIGNAL_BROWSER_URL ?? "http://127.0.0.1:5173";

export default defineConfig({
  testDir: "./tests",
  timeout: 90000,
  expect: { timeout: 12000 },
  workers: 1,
  use: {
    baseURL,
    acceptDownloads: true,
    launchOptions: { executablePath: process.env.ROOTSIGNAL_BROWSER_EXECUTABLE },
  },
  webServer: process.env.ROOTSIGNAL_BROWSER_URL ? undefined : {
    command: "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort",
    url: baseURL,
    reuseExistingServer: true,
  },
});
