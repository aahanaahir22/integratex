import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: './tests',
  workers: 1,
  timeout: 35_000,
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.IX_BROWSER_URL ?? 'http://127.0.0.1:5173',
    launchOptions: process.env.IX_CHROME ? {
      executablePath: process.env.IX_CHROME,
      args: ['--no-sandbox', '--disable-dev-shm-usage'],
    } : {},
  },
})
