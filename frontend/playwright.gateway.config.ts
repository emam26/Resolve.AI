import { defineConfig } from "@playwright/test";
import { fileURLToPath } from "node:url";

// Mock-only gateway and public-page browser suite: it never starts a backend or consumes local .env.
export default defineConfig({
  testDir: "./tests/e2e",
  testMatch: ["ai-gateway.spec.ts", "public-pages.spec.ts"],
  workers: 1,
  reporter: "list",
  use: { baseURL: "http://127.0.0.1:18682", trace: "retain-on-failure" },
  webServer: {
    command: "npm run dev -- --host 127.0.0.1 --port 18682 --strictPort",
    cwd: fileURLToPath(new URL(".", import.meta.url)),
    url: "http://127.0.0.1:18682",
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      VITE_API_BASE_URL: "http://127.0.0.1:18682",
      VITE_AUTH_MODE: process.env.VITE_AUTH_MODE ?? "demo",
      VITE_PUBLIC_CONTACT_EMAIL: process.env.VITE_PUBLIC_CONTACT_EMAIL ?? "",
    },
  },
});
