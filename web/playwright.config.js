// Browser acceptance for the Togs & Dogs pilot web app (local only).
//
// Safety model:
// - The app is built/served locally by Vite with VITE_API_URL pointing at a
//   same-origin path (/e2e-api) and dummy Cognito pool/client ids.
// - Every test installs a network guard (e2e/support/network.js) that answers
//   /e2e-api from in-memory fixtures and ABORTS every request that is not to the
//   local dev server. Nothing can reach AWS, Cognito, Stripe, Google or the live site.
// - Sessions are synthetic tokens written to localStorage (no real identities).
// - Service workers are blocked so they cannot bypass the guard.
//
// Runs with the locally installed Microsoft Edge by default (no browser download).
// Set E2E_BROWSER_CHANNEL=chrome to use Chrome, or leave empty for bundled Chromium.
import { defineConfig } from '@playwright/test';

const PORT = Number(process.env.E2E_PORT || 4317);
const OUTPUT_DIR = process.env.E2E_OUTPUT_DIR || 'e2e-results';
const channel = process.env.E2E_BROWSER_CHANNEL === undefined ? 'msedge' : (process.env.E2E_BROWSER_CHANNEL || undefined);

export default defineConfig({
  testDir: './e2e',
  outputDir: `${OUTPUT_DIR}/artifacts`,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [['list'], ['json', { outputFile: `${OUTPUT_DIR}/results.json` }]],
  use: {
    baseURL: `http://localhost:${PORT}`,
    channel,
    serviceWorkers: 'block',
    trace: 'off',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 } },
  ],
  webServer: {
    command: `node node_modules/vite/bin/vite.js --port ${PORT} --strictPort --host localhost`,
    url: `http://localhost:${PORT}`,
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      VITE_API_URL: `http://localhost:${PORT}/e2e-api`,
      VITE_COGNITO_USER_POOL_ID: 'us-east-1_E2EPOOL',
      VITE_COGNITO_CLIENT_ID: 'e2eclientid',
      VITE_REGION: 'us-east-1',
    },
  },
});
