import { defineConfig } from '@playwright/test';

const port = process.env.RESOLVEAI_PLAYWRIGHT_FRONTEND_PORT ?? '18742';
export default defineConfig({
  testDir: './tests/e2e',
  use: { baseURL: `http://127.0.0.1:${port}` },
  webServer: {
    command: `npm run dev -- --host 127.0.0.1 --port ${port} --strictPort`,
    url: `http://127.0.0.1:${port}`,
    timeout: 30000,
  },
});
