import fs from 'node:fs/promises';
import path from 'node:path';
import { test } from '@playwright/test';
import { allowRelatedAuthRequest, authenticatedArtifactPolicy, loginWithCredentials, readCredentials } from './auth.mjs';
import { executeManifest, loadInput } from './runtime.mjs';

const input = await loadInput();
const outputFile = process.env.UI_TEST_OUTPUT_FILE;
const artifactDir = process.env.UI_TEST_ARTIFACT_DIR || path.resolve('ui-test-artifacts');
const targetHost = new URL(input.url).hostname.toLowerCase();
const targetOrigin = new URL(input.url).origin;
const allowedHosts = new Set([targetHost, ...(input.allowed_hosts || []).map((value) => String(value).toLowerCase())]);
const credentials = await readCredentials(process.env.UI_TEST_CREDENTIAL_FILE);

function isAllowedHost(hostname) {
  const host = hostname.toLowerCase();
  return allowedHosts.has(host) || [...allowedHosts].some((value) => value.startsWith('*.') && host.endsWith(value.slice(1)));
}

test.use({
  viewport: input.manifest?.execution?.viewport || { width: 1440, height: 900 },
  locale: input.manifest?.execution?.locale || 'zh-CN',
  timezoneId: input.manifest?.execution?.timezone || 'Asia/Shanghai',
  ...authenticatedArtifactPolicy(credentials),
});

test(input.manifest?.title || 'generated UI test', async ({ page }, testInfo) => {
  const allowedOrigins = new Set([targetOrigin]);
  const consoleErrors = [];
  await page.route('**/*', async (route) => {
    const requestUrl = new URL(route.request().url());
    if (['http:', 'https:'].includes(requestUrl.protocol) && !isAllowedHost(requestUrl.hostname)
      && !allowRelatedAuthRequest(route.request(), targetOrigin, allowedOrigins)) {
      await route.abort('blockedbyclient');
      return;
    }
    await route.continue();
  });
  await loginWithCredentials(page, input.url, credentials);
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text());
  });
  try {
    const execution = await executeManifest(page, input.manifest, artifactDir, {
      baselines: input.baselines || {},
      testInfo,
      skipInitialGoto: Boolean(credentials),
    });
    if (outputFile) {
      await fs.writeFile(outputFile, JSON.stringify({ status: 'passed', ...execution, console_errors: consoleErrors }, null, 2), 'utf8');
    }
  } catch (error) {
    if (outputFile) {
      await fs.writeFile(outputFile, JSON.stringify({
        status: 'failed',
        error_category: 'browser_assertion',
        message: error?.stack || String(error),
        checkpoints: error?.checkpoints || [],
        healing: error?.healing || [],
        console_errors: consoleErrors,
      }, null, 2), 'utf8');
    }
    throw error;
  }
});
