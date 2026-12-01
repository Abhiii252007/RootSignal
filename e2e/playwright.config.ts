import { tmpdir } from "node:os";
import { delimiter, resolve } from "node:path";
import { randomUUID } from "node:crypto";
import { existsSync } from "node:fs";
import { defineConfig } from "../frontend/node_modules/@playwright/test/index.js";

const root = resolve(__dirname, "..");
const port = process.env.ROOTSIGNAL_E2E_PORT ?? "8764";
const baseURL = `http://127.0.0.1:${port}`;
const installedChrome = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const executablePath = process.env.ROOTSIGNAL_CHROME_PATH
  || (process.platform === "win32" && existsSync(installedChrome) ? installedChrome : undefined);

export default defineConfig({
  testDir: __dirname,
  outputDir: resolve(tmpdir(), "rootsignal-playwright", randomUUID()),
  workers: 1,
  use: {
    baseURL,
    browserName: "chromium",
    launchOptions: executablePath ? { executablePath } : undefined,
  },
  webServer: {
    command: "python -m e2e.serve",
    cwd: root,
    url: `${baseURL}/health`,
    reuseExistingServer: false,
    env: {
      ROOTSIGNAL_E2E_PORT: port,
      PYTHONDONTWRITEBYTECODE: "1",
      PYTHONPATH: process.env.PYTHONPATH ?? [resolve(root, ".deps"), resolve(root, ".model-deps")].join(delimiter),
    },
  },
});
