import { defineConfig, devices } from '@playwright/test';
import { BASE_URL, PORT, TIMEZONE } from './config/env';

// Conventions: README.md. Builds the frontend and runs it on a throwaway backend (start-backend.sh).
export default defineConfig({
  testDir: './tests',
  fullyParallel: true, // every test has its own teacher, so tests share no data
  workers: process.env.CI ? 2 : 3,
  retries: 0, // a flaky test is a bug to find, not to retry
  forbidOnly: !!process.env.CI,
  timeout: 30_000,
  expect: { timeout: 5_000 },
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: BASE_URL,
    locale: 'uk-UA',
    timezoneId: TIMEZONE,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: 'npm --prefix ../frontend run build --silent && bash start-backend.sh',
    url: `${BASE_URL}/api/health`,
    env: { E2E_PORT: String(PORT) },
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
