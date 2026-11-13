import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import {
  authenticatedArtifactPolicy,
  loginWithCredentials,
  readCredentials,
} from './auth.mjs';

function locator(name, visible, calls) {
  return {
    first() { return this; },
    async count() { return visible ? 1 : 0; },
    async isVisible() { return visible; },
    async fill(value) { calls.push({ action: 'fill', name, value }); },
    async click() { calls.push({ action: 'click', name }); },
  };
}

test('credential file is parsed without exposing values through artifact policy', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'cc-test-auth-'));
  const filename = path.join(root, 'credentials.json');
  try {
    await fs.writeFile(filename, JSON.stringify({ username: 'alice', password: 'secret-value' }), 'utf8');
    assert.deepEqual(await readCredentials(filename), { username: 'alice', password: 'secret-value' });
    assert.deepEqual(authenticatedArtifactPolicy(await readCredentials(filename)), { trace: 'off', video: 'off' });
    assert.deepEqual(authenticatedArtifactPolicy(null), {});
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('deterministic credential login fills common controls and never includes secrets in errors', async () => {
  const calls = [];
  const username = locator('username', true, calls);
  const password = locator('password', true, calls);
  const submit = locator('submit', true, calls);
  let currentUrl = 'https://example.test/login';
  const page = {
    async goto(url) { calls.push({ action: 'goto', url }); },
    url() { return currentUrl; },
    getByLabel(pattern) { return pattern.source.includes('password') ? password : username; },
    getByRole(role) { return role === 'button' ? submit : username; },
    locator(selector) { return selector.includes('password') ? password : selector.includes('submit') ? submit : username; },
    async waitForLoadState() {},
    async waitForTimeout() { currentUrl = 'https://example.test/account'; },
  };

  await loginWithCredentials(
    page,
    'https://example.test/login',
    { username: 'alice-login', password: 'super-secret-password' },
  );

  assert.deepEqual(calls.slice(0, 4), [
    { action: 'goto', url: 'https://example.test/login' },
    { action: 'fill', name: 'username', value: 'alice-login' },
    { action: 'fill', name: 'password', value: 'super-secret-password' },
    { action: 'click', name: 'submit' },
  ]);

  const rejectedPage = {
    ...page,
    url: () => 'https://example.test/login',
    async waitForTimeout() {},
  };
  await assert.rejects(
    loginWithCredentials(
      rejectedPage,
      'https://example.test/login',
      { username: 'alice-login', password: 'super-secret-password' },
      { locatorTimeoutMs: 0 },
    ),
    (error) => error.message.includes('auth_login_error') && !error.message.includes('alice-login') && !error.message.includes('super-secret-password'),
  );

  await assert.rejects(
    loginWithCredentials(
      { ...page, getByLabel: () => locator('missing', false, calls), getByRole: () => locator('missing', false, calls), locator: () => locator('missing', false, calls) },
      'https://example.test/login',
      { username: 'alice-login', password: 'super-secret-password' },
      { locatorTimeoutMs: 0 },
    ),
    (error) => !error.message.includes('alice-login') && !error.message.includes('super-secret-password'),
  );
});
