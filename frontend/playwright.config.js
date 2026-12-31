import { defineConfig, devices } from '@playwright/test';

const port = Number(process.env.E2E_PORT) || 8099;

export default defineConfig({
  testDir: 'e2e',
  // Alle Tests teilen sich einen Server mit Beispielbüchern.
  workers: 1,
  timeout: 20_000,
  expect: { timeout: 5_000 },
  retries: process.env.CI ? 1 : 0,
  reporter: 'list',
  use: { baseURL: `http://127.0.0.1:${port}`, locale: 'de-DE', trace: 'off', screenshot: 'only-on-failure' },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'handy', use: { ...devices['Pixel 7'] }, testMatch: /reader/ },
  ],
  webServer: {
    command: `./e2e/server.sh ${port}`,
    url: `http://127.0.0.1:${port}/api/health`,
    timeout: 60_000,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 },
  },
});
