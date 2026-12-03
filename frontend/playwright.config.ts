import { defineConfig } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { localBackendEnv } from "./tests/e2e/local-backend";

const frontendRoot = fileURLToPath(new URL(".", import.meta.url));
const repositoryRoot = fileURLToPath(new URL("..", import.meta.url));
const pythonExecutable = process.env.RESOLVEAI_PYTHON ?? (
  process.platform === "win32"
    ? `${repositoryRoot}\\.venv\\Scripts\\python.exe`
    : `${repositoryRoot}/.venv/bin/python`
);
const npmExecutable = process.platform === "win32" ? "npm.cmd" : "npm";
const configuredBrowser = process.env.RESOLVEAI_PLAYWRIGHT_EXECUTABLE;
const apiPort = process.env.RESOLVEAI_PLAYWRIGHT_API_PORT ?? "18671";
const frontendPort = process.env.RESOLVEAI_PLAYWRIGHT_FRONTEND_PORT ?? "18672";
for (const port of [apiPort, frontendPort]) {
  if (!/^\d+$/.test(port) || Number(port) < 1 || Number(port) > 65535) {
    throw new Error("Playwright ports must be valid TCP port numbers");
  }
}
if (Number(apiPort) === Number(frontendPort)) throw new Error("Playwright ports must be distinct");
const apiBaseUrl = `http://127.0.0.1:${apiPort}`;

export default defineConfig({
  testDir: "./tests/e2e",
  fullyParallel: false,
  // The functional suite shares one synthetic API process and its admission
  // state; serial workers keep the local fixture deterministic and avoid
  // treating concurrent test setup as customer traffic.
  workers: 1,
  reporter: "list",
  use: {
    baseURL: `http://127.0.0.1:${frontendPort}`,
    trace: "retain-on-failure",
    ...(configuredBrowser ? { launchOptions: { executablePath: configuredBrowser } } : {}),
  },
  webServer: [
    {
      command: `"${pythonExecutable}" -m uvicorn backend.tests.browser_app:create_browser_app --factory --host 127.0.0.1 --port ${apiPort}`,
      cwd: repositoryRoot,
      url: `http://127.0.0.1:${apiPort}/docs`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: localBackendEnv(frontendPort),
    },
    {
      command: `${npmExecutable} run dev -- --host 127.0.0.1 --port ${frontendPort} --strictPort`,
      cwd: frontendRoot,
      url: `http://127.0.0.1:${frontendPort}`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        VITE_API_BASE_URL: apiBaseUrl,
      },
    },
  ],
});
