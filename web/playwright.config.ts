import { defineConfig, devices } from '@playwright/test';

// no node types in this project
declare const process: { env: Record<string, string | undefined> };

const PORT = 4319;

export default defineConfig({
  testDir: './browser',
  timeout: 120_000,
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  reporter: 'list',
  use: { baseURL: `http://127.0.0.1:${PORT}` },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    { name: 'webkit', use: { ...devices['Desktop Safari'] } },
  ],
  webServer: {
    command: `npm run dev -- --host 127.0.0.1 --port ${PORT} --strictPort`,
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: false,
    // the check answers /api itself; should one call slip through, the dev proxy points at a closed port
    env: { MF_WEB_PORT: '1', VITE_MOCK: '0' },
  },
});
