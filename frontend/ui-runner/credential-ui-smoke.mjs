import process from 'node:process';
import { chromium } from 'playwright';

const password = process.env.UI_SMOKE_PASSWORD;
if (!password) throw new Error('UI_SMOKE_PASSWORD is required');

const browser = await chromium.launch({ headless: true, executablePath: chromium.executablePath() });
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto(process.env.UI_SMOKE_BASE_URL || 'http://localhost:8080', { waitUntil: 'domcontentloaded' });
  await page.getByPlaceholder('用户名').fill(process.env.UI_SMOKE_USERNAME || 'admin');
  await page.getByPlaceholder('密码').fill(password);
  await page.getByRole('button', { name: /登\s*录/ }).click();
  await page.waitForURL(/dashboard/, { timeout: 15000 });
  await page.goto(new URL('/auto-test/ui', page.url()).toString(), { waitUntil: 'networkidle' });
  await page.getByRole('button', { name: '新建场景' }).click();
  await page.getByLabel('登录账号').waitFor({ state: 'visible' });
  await page.getByLabel('登录密码').waitFor({ state: 'visible' });
  const legacyFieldCount = await page.getByText('登录状态引用', { exact: true }).count();
  await page.setViewportSize({ width: 390, height: 844 });
  const mobileHorizontalOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
  );
  process.stdout.write(`${JSON.stringify({
    url: page.url(),
    credential_fields: true,
    legacy_field_count: legacyFieldCount,
    mobile_horizontal_overflow: mobileHorizontalOverflow,
  })}\n`);
} finally {
  await browser.close();
}
