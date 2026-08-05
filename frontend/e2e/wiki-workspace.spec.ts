import { expect, test, chromium, type Page } from '@playwright/test';
import path from 'node:path';

const edgePath = process.env.EDGE_PATH || 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const baseURL = process.env.E2E_BASE_URL || 'http://localhost:8080';
const outputDir = process.env.E2E_OUTPUT_DIR || path.join(process.cwd(), 'test-results');

async function login(page: Page) {
  await page.goto(`${baseURL}/login`);
  await page.getByPlaceholder('用户名').fill(process.env.E2E_USERNAME || 'admin');
  await page.getByPlaceholder('密码').fill(process.env.E2E_PASSWORD || 'admin123');
  await page.getByRole('button', { name: /登\s*录/ }).click();
  await expect(page).toHaveURL(/dashboard/);
}

async function assertWorkspace(page: Page, suffix: string) {
  const runtimeErrors: string[] = [];
  page.on('pageerror', (error) => runtimeErrors.push(error.message));
  await login(page);
  await page.goto(`${baseURL}/knowledge/wiki`);
  await expect(page.getByRole('heading', { name: 'Wiki' })).toBeVisible();
  await expect(page.getByText('概要 Wiki')).toHaveCount(0);
  await expect(page.getByText('链接图')).toHaveCount(0);
  await expect(page.getByText('健康检查')).toHaveCount(0);
  await expect(page.getByRole('tab', { name: /文档库/ })).toBeVisible();
  await page.screenshot({ path: path.join(outputDir, `wiki-library-${suffix}.png`), fullPage: true });

  const openButton = page.getByRole('button', { name: '打开' }).first();
  await expect(openButton).toBeVisible();
  await openButton.click();
  await expect(page.getByLabel('打开原文片段')).toBeVisible();
  await page.screenshot({ path: path.join(outputDir, `wiki-document-${suffix}.png`), fullPage: true });

  await page.getByLabel('打开原文片段').click();
  await expect(page.getByText('Chunk 是原文档拆分出的检索片段')).toBeVisible();
  await page.waitForTimeout(450);
  const drawerBox = await page.locator('.ant-drawer-content-wrapper').boundingBox();
  expect(drawerBox).not.toBeNull();
  expect(drawerBox!.x).toBeGreaterThanOrEqual(0);
  expect(drawerBox!.x + drawerBox!.width).toBeLessThanOrEqual(page.viewportSize()!.width + 1);
  await page.screenshot({ path: path.join(outputDir, `wiki-chunks-${suffix}.png`), fullPage: true });

  if (suffix === 'desktop') {
    await page.locator('.ant-drawer-close').click();
    await page.getByRole('tab', { name: /文档库/ }).click();
    await page.getByRole('button', { name: '打开' }).nth(1).click();
    await expect(page.locator('.file-preview-docx article')).toBeVisible({ timeout: 30_000 });
    await page.screenshot({ path: path.join(outputDir, 'wiki-docx-desktop.png'), fullPage: true });
  }
  expect(runtimeErrors).toEqual([]);
}

test('Wiki original-document workspace works on desktop and narrow screens', async () => {
  test.setTimeout(120_000);
  const browser = await chromium.launch({ executablePath: edgePath, headless: true });
  try {
    const desktop = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await assertWorkspace(desktop, 'desktop');
    await desktop.close();

    const narrow = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true });
    await assertWorkspace(narrow, 'narrow');
    await narrow.close();
  } finally {
    await browser.close();
  }
});
