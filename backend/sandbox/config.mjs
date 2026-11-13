import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const input = JSON.parse(fs.readFileSync('/tmp/task.json', 'utf8'));
const root = '/work/project';
const runnerConfigVersion = process.env.UI_SCRIPT_RUNNER_CONFIG_VERSION || 'unknown';
fs.mkdirSync('/results', { recursive: true });
fs.writeFileSync(
  '/results/runner-version.json',
  JSON.stringify({ version: runnerConfigVersion, screenshot: 'on' }),
  'utf8',
);
fs.writeFileSync(
  '/results/execution-mode.json',
  JSON.stringify({ execution_mode: input.execution_mode || 'standard' }),
  'utf8',
);
let projectConfig = {};
if (input.config_path) {
  const imported = await import(pathToFileURL(path.join(root, input.config_path)).href);
  projectConfig = imported.default || imported;
}
const use = {
  ...(projectConfig.use || {}),
  headless: true,
  browserName: 'chromium',
  launchOptions: { executablePath: '/usr/bin/chromium' },
  proxy: { server: 'http://gateway:8080' },
  trace: 'retain-on-failure',
  // Every UI test needs visual evidence in the report, including successful runs.
  screenshot: 'on',
  // System ffmpeg is available; Playwright's bundled ffmpeg is not downloaded.
  video: 'off',
};
export default {
  ...projectConfig,
  testDir: root,
  testMatch: input.entrypoint,
  outputDir: '/results/artifacts',
  snapshotPathTemplate: '/results/snapshots/{testFilePath}/{arg}{ext}',
  workers: 1,
  fullyParallel: false,
  forbidOnly: true,
  retries: input.retries || 0,
  timeout: Math.min(input.timeout_seconds * 1000, 120000),
  globalTimeout: input.timeout_seconds * 1000,
  projects: (projectConfig.projects || [{}]).map((project, index) => ({
    ...project, name: project.name || `chromium-${index}`, testDir: root,
    testMatch: input.entrypoint, outputDir: '/results/artifacts',
    use: { ...(project.use || {}), ...use },
  })),
  reporter: [
    ['json', { outputFile: '/results/results.json' }],
    ['junit', { outputFile: '/results/junit.xml' }],
    ['html', { outputFolder: '/results/html', open: 'never' }],
  ],
  use,
};
