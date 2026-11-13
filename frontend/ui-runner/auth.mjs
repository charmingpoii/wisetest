import fs from 'node:fs/promises';
import { chromium } from 'playwright';

const USERNAME_PATTERN = /username|user name|email|account|login|用户名|账号|邮箱|手机号/i;
const PASSWORD_PATTERN = /password|passcode|密码|口令/i;
const LOGIN_PATTERN = /sign\s*in|log\s*in|submit|登录|登\s*录/i;

async function firstVisible(candidates, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  do {
    for (const candidate of candidates) {
      try {
        const count = await candidate.count();
        const limit = Math.min(count, 30);
        for (let index = 0; index < limit; index += 1) {
          const locator = typeof candidate.nth === 'function'
            ? candidate.nth(index)
            : candidate.first();
          if (await locator.isVisible()) return locator;
        }
      } catch {
        // Try the next deterministic locator.
      }
    }
    if (Date.now() < deadline) await new Promise((resolve) => setTimeout(resolve, 100));
  } while (Date.now() < deadline);
  return null;
}

async function findLoginControls(page, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  do {
    const contexts = typeof page.frames === 'function' ? page.frames().slice().reverse() : [page];
    for (const context of contexts) {
      const username = await firstVisible([
        context.getByLabel(USERNAME_PATTERN),
        context.getByRole('textbox', { name: USERNAME_PATTERN }),
        context.locator('input[autocomplete="username"], input[type="email"], input[name*="user" i], input[name*="email" i], input[type="text"]'),
      ], Math.min(500, Math.max(0, deadline - Date.now())));
      const password = await firstVisible([
        context.getByLabel(PASSWORD_PATTERN),
        context.locator('input[type="password"], input[autocomplete="current-password"]'),
      ], Math.min(500, Math.max(0, deadline - Date.now())));
      const submit = await firstVisible([
        context.getByRole('button', { name: LOGIN_PATTERN }),
        context.locator('button[type="submit"], input[type="submit"]'),
      ], Math.min(500, Math.max(0, deadline - Date.now())));
      if (username && password && submit) return { username, password, submit };
    }
    if (Date.now() < deadline) await new Promise((resolve) => setTimeout(resolve, 100));
  } while (Date.now() < deadline);
  return null;
}

export function allowRelatedAuthRequest(request, targetOrigin, allowedOrigins = new Set([targetOrigin])) {
  const requestUrl = new URL(request.url());
  if (!['http:', 'https:'].includes(requestUrl.protocol) || allowedOrigins.has(requestUrl.origin)) return true;
  const referer = request.headers()?.referer;
  if (!referer) return false;
  try {
    const refererOrigin = new URL(referer).origin;
    if (!allowedOrigins.has(refererOrigin)) return false;
    allowedOrigins.add(requestUrl.origin);
    return true;
  } catch {
    return false;
  }
}

export async function readCredentials(filename) {
  if (!filename) return null;
  let parsed;
  try {
    parsed = JSON.parse(await fs.readFile(filename, 'utf8'));
  } catch {
    throw new Error('auth_credentials_error: unable to read UI credentials');
  }
  if (typeof parsed?.username !== 'string' || !parsed.username || typeof parsed?.password !== 'string' || !parsed.password) {
    throw new Error('auth_credentials_error: invalid UI credentials');
  }
  return { username: parsed.username, password: parsed.password };
}

export function authenticatedArtifactPolicy(credentials) {
  return credentials ? { trace: 'off', video: 'off' } : {};
}

export async function loginWithCredentials(page, url, credentials, options = {}) {
  if (!credentials) return;
  const locatorTimeoutMs = options.locatorTimeoutMs ?? 15000;
  try {
    await page.goto(url, { waitUntil: 'domcontentloaded' });
    let controls = await findLoginControls(page, Math.min(locatorTimeoutMs, 3000));
    if (!controls && typeof page.getText === 'function') {
      const loginEntry = await firstVisible([
        page.getText('登录', { exact: true }),
      ], Math.min(locatorTimeoutMs, 3000));
      if (loginEntry) {
        await loginEntry.click();
        await page.waitForTimeout(300);
        controls = await findLoginControls(page, locatorTimeoutMs);
      }
    } else if (!controls && typeof page.getByText === 'function') {
      const loginEntry = await firstVisible([
        page.getByText('登录', { exact: true }),
      ], Math.min(locatorTimeoutMs, 3000));
      if (loginEntry) {
        await loginEntry.click();
        await page.waitForTimeout(300);
        controls = await findLoginControls(page, locatorTimeoutMs);
      }
    }
    if (!controls) throw new Error('login controls not found');
    const { username, password, submit } = controls;
    const loginPageUrl = typeof page.url === 'function' ? page.url() : url;
    await username.fill(credentials.username);
    await password.fill(credentials.password);
    await submit.click();
    await page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {});
    await page.waitForTimeout(300);
    const currentUrl = typeof page.url === 'function' ? page.url() : loginPageUrl;
    const passwordStillVisible = await password.isVisible().catch(() => false);
    if (currentUrl === loginPageUrl && passwordStillVisible) throw new Error('login did not leave the credential form');
  } catch {
    throw new Error('auth_login_error: deterministic username/password login failed');
  }
}

export async function prepareAuthenticatedStorageState({
  credentials,
  filename,
  url,
  browserExecutable,
  browserType = chromium,
}) {
  const browser = await browserType.launch(browserExecutable ? { executablePath: browserExecutable } : {});
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
    const page = await context.newPage();
    const target = new URL(url);
    const allowedOrigins = new Set([target.origin]);
    await page.route('**/*', async (route) => {
      if (!allowRelatedAuthRequest(route.request(), target.origin, allowedOrigins)) {
        await route.abort('blockedbyclient');
        return;
      }
      await route.continue();
    });
    await loginWithCredentials(page, url, credentials);
    await context.storageState({ path: filename });
  } finally {
    await browser.close();
  }
}
