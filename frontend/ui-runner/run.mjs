import fs from 'node:fs/promises';
import path from 'node:path';
import process from 'node:process';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const outputFile = process.env.UI_TEST_OUTPUT_FILE;
const artifactDir = process.env.UI_TEST_ARTIFACT_DIR || path.resolve('ui-test-artifacts');
await fs.mkdir(artifactDir, { recursive: true });
const runnerDir = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(runnerDir, '..');
const cli = path.join(frontendDir, 'node_modules', '@playwright', 'test', 'cli.js');
const spec = path.relative(frontendDir, path.join(runnerDir, 'task.spec.mjs')).split(path.sep).join('/');
const completed = spawnSync(
  process.execPath,
  [cli, 'test', spec, '--config', path.join(runnerDir, 'playwright.config.mjs'), '--workers=1'],
  { cwd: frontendDir, env: process.env, encoding: 'utf8', maxBuffer: 10 * 1024 * 1024 },
);
let result;
try {
  result = outputFile ? JSON.parse(await fs.readFile(outputFile, 'utf8')) : null;
} catch {
  result = null;
}
if (!result && outputFile) {
  result = {
    status: 'infrastructure_error',
    error_category: 'playwright_test_runner',
    message: (completed.stderr || completed.stdout || completed.error?.message || 'Playwright Test did not produce a result').slice(-4000),
  };
  await fs.writeFile(outputFile, JSON.stringify(result, null, 2), 'utf8');
}
if (result && outputFile) {
  const artifacts = [];
  // Checkpoint screenshots are written beside the result file while traces and
  // videos are written under playwright-results. Keep approved snapshots out
  // of notification attachments.
  async function collectArtifacts(directory) {
    for (const entry of await fs.readdir(directory, { withFileTypes: true }).catch(() => [])) {
      if (entry.isDirectory() && entry.name === 'expected') continue;
      const absolute = path.join(directory, entry.name);
      if (entry.isDirectory()) await collectArtifacts(absolute);
      else if (/\.(?:png|zip|webm)$/i.test(entry.name) && !result.checkpoints?.some((checkpoint) => path.resolve(checkpoint.path) === path.resolve(absolute))) {
        artifacts.push({ name: entry.name, path: absolute });
      }
    }
  }
  await collectArtifacts(artifactDir);
  result.artifacts = artifacts;
  await fs.writeFile(outputFile, JSON.stringify(result, null, 2), 'utf8');
}
if (completed.status !== 0 || result?.status !== 'passed') process.exitCode = 1;
