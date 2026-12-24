import { defineConfig } from '@playwright/test'
import { resolve } from 'node:path'

export default defineConfig({
  testDir: './tests',
  workers: 1,
  use: { baseURL: 'http://127.0.0.1:8765', channel: 'chrome', headless: true },
  webServer: {
    cwd: resolve(import.meta.dirname, '..'),
    command: 'backend\\.venv\\Scripts\\python.exe -m backend.tests.customer_fixture',
    url: 'http://127.0.0.1:8765/health',
    timeout: 60000,
  },
})
