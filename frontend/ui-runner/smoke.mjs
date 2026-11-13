import fs from 'node:fs/promises';
import path from 'node:path';
import { chromium } from 'playwright';

const outputDir = path.resolve('.tmp-ui-smoke');
await fs.mkdir(outputDir, { recursive: true });

const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.UI_TEST_BROWSER_EXECUTABLE || chromium.executablePath(),
});
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const response = await page.goto(process.argv[2] || 'http://127.0.0.1:5173', {
    waitUntil: 'networkidle',
  });
  await page.screenshot({ path: path.join(outputDir, 'platform.png'), fullPage: true });
  const bodyText = (await page.locator('body').innerText()).trim();
  await fs.writeFile(
    path.join(outputDir, 'platform.json'),
    JSON.stringify({
      status: response?.status(),
      title: await page.title(),
      bodyText: bodyText.slice(0, 1000),
      screenshot: path.join(outputDir, 'platform.png'),
    }, null, 2),
    'utf8',
  );
  if (!response?.ok() || !bodyText) process.exitCode = 1;
} finally {
  await browser.close();
}
