import path from 'node:path';
import { defineConfig } from '@playwright/test';

const artifactDir = process.env.UI_TEST_ARTIFACT_DIR || path.resolve('ui-test-artifacts');

export default defineConfig({
  testDir: path.resolve('ui-runner'),
  outputDir: path.join(artifactDir, 'playwright-results'),
  snapshotPathTemplate: path.join(artifactDir, 'expected', '{arg}{ext}'),
  reporter: [['line']],
  timeout: Number(process.env.UI_TEST_CASE_TIMEOUT_MS || 120000),
  fullyParallel: false,
  workers: 1,
  use: {
    headless: true,
    launchOptions: process.env.UI_TEST_BROWSER_EXECUTABLE
      ? { executablePath: process.env.UI_TEST_BROWSER_EXECUTABLE }
      : {},
    trace: 'retain-on-failure',
    video: 'retain-on-failure',
  },
});
