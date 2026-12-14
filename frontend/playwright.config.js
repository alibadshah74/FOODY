import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 2 : 0,
  reporter: [['list'], ['html', { open: 'never' }]],
  expect: {
    timeout: 15000,
  },
  use: {
    baseURL: 'http://127.0.0.1:5173',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    { name: 'firefox', use: { ...devices['Desktop Firefox'] } },
    { name: 'webkit', use: { ...devices['Desktop Safari'] } },
  ],
  webServer: [
    {
      command: 'npm run dev -- --host 127.0.0.1',
      url: 'http://127.0.0.1:5173',
      reuseExistingServer: !process.env.CI,
      timeout: 120000,
    },
    {
      command: 'python manage.py runserver 127.0.0.1:8000 --noreload',
      cwd: '../backend',
      // Keep production throttles intact while allowing repeatable local browser
      // verification to create and authenticate isolated test users.
      env: {
        DJANGO_LOGIN_THROTTLE_RATE: '100/minute',
      },
      url: 'http://127.0.0.1:8000/api/v1/readiness/',
      reuseExistingServer: !process.env.CI,
      timeout: 120000,
    },
  ],
})

