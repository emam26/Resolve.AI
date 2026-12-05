import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests/e2e",
  use: { baseURL: "http://127.0.0.1:18672" },
  webServer: {
    command: "npm run dev -- --host 127.0.0.1 --port 18672 --strictPort",
    url: "http://127.0.0.1:18672",
    reuseExistingServer: true,
    timeout: 30000,
  },
});
