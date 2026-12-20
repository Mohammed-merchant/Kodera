import { defineConfig, devices } from "@playwright/test";

// End-to-end tests of both dashboards against a running stack with the seed data:
//   API on :8000 (uv run python -m app.seed; uv run uvicorn app.main:app), dashboards on :3000
//   (npm run dev), then: npm run e2e
// They change demo data (drafts, notes, webhooks): use a local database.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "mobile", use: { ...devices["Pixel 7"] }, testMatch: /mobile\.spec\.ts/ },
  ],
});
