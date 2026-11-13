import fs from 'node:fs/promises';
import path from 'node:path';
import { chromium } from 'playwright';

const baseUrl = process.argv[2] || 'http://127.0.0.1:5173';
const outputDir = path.resolve(process.env.UI_SMOKE_OUTPUT_DIR || '.tmp-ui-workbench-acceptance');
await fs.mkdir(outputDir, { recursive: true });

const user = {
  id: 1,
  username: 'admin',
  email: 'admin@example.com',
  full_name: 'Administrator',
  role_id: 1,
  is_active: true,
  is_superuser: false,
  last_login: null,
  created_at: '2026-08-17T00:00:00Z',
  updated_at: '2026-08-17T00:00:00Z',
};
const permissions = [
  'ui_test:view', 'ui_test:create', 'ui_test:generate', 'ui_test:approve', 'ui_test:execute',
  'ui_test:script_view', 'ui_test:script_import', 'ui_test:script_build',
  'ui_test:script_approve', 'ui_test:script_execute', 'ui_test:environment_manage',
];
const menus = [{
  id: 1,
  name: '自动化测试',
  path: '/auto-test',
  icon: 'RobotOutlined',
  sort_order: 1,
  is_visible: true,
  children: [{
    id: 2,
    name: 'URL UI 测试',
    path: '/auto-test/ui',
    icon: 'ExperimentOutlined',
    sort_order: 1,
    is_visible: true,
    permissions: permissions.map((code, index) => ({ id: index + 1, code, name: code, action: 'view' })),
  }],
}];
const scenario = {
  id: 1,
  name: '商城登录与下单',
  url: 'https://shop.example.com/login',
  scenario_description: '登录后搜索商品，加入购物车并提交订单，验证订单创建成功。',
  status: 'review_pending',
  environment: {},
  has_credentials: false,
  recipients: ['qa@example.com'],
  created_by: 1,
  created_at: '2026-08-17T01:00:00Z',
  updated_at: '2026-08-17T01:00:00Z',
  cases: [],
};
const scriptAsset = {
  id: 51,
  name: '结算页回归脚本',
  description: '由测试团队维护的 Playwright 单文件脚本',
  source_type: 'single_spec',
  status: 'approved',
  approved_version_id: 501,
  archived_at: null,
  versions: [{
    id: 501, asset_id: 51, version_number: 3, source_type: 'single_spec', status: 'approved',
    entrypoint: 'checkout.spec.ts', config_path: null, source_hash: 'a'.repeat(64),
    dependency_lock_hash: null, validation_results: { build: 'passed' },
    file_manifest: [{ path: 'checkout.spec.ts', size: 842, sha256: 'b'.repeat(64) }],
    created_at: '2026-09-15T01:00:00Z',
  }],
};
const environment = {
  id: 61, name: '预发布环境', description: '结算链路预发布环境',
  variables: { BASE_URL: 'https://shop.example.com' }, secret_names: ['TEST_PASSWORD'],
  allowed_hosts: ['shop.example.com'], revision: 4, archived_at: null,
};

const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.UI_TEST_BROWSER_EXECUTABLE || chromium.executablePath(),
});
try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await page.addInitScript(({ user }) => {
    localStorage.setItem('token', JSON.stringify({ access_token: 'smoke-token', token_type: 'bearer', expires_in: 3600 }));
    localStorage.setItem('user', JSON.stringify(user));
  }, { user });
  await page.route('**/api/auth/me', (route) => route.fulfill({ json: { code: 200, data: user } }));
  await page.route('**/api/auth/menus', (route) => route.fulfill({ json: { code: 200, data: menus } }));
  await page.route('**/api/ui-test/scenarios**', (route) => route.fulfill({ json: { code: 200, data: { total: 1, items: [scenario] } } }));
  await page.route('**/api/ui-test/schedules**', (route) => route.fulfill({ json: { code: 200, data: { total: 0, items: [] } } }));
  await page.route('**/api/ui-test/script-assets**', (route) => route.fulfill({ json: { code: 200, data: { total: 1, items: [scriptAsset] } } }));
  await page.route('**/api/ui-test/environments**', (route) => route.fulfill({ json: { code: 200, data: { items: [environment] } } }));
  await page.goto(`${baseUrl}/auto-test/ui`, { waitUntil: 'networkidle' });
  await page.getByText('URL UI 测试', { exact: true }).last().waitFor();
  await page.getByRole('tab', { name: '脚本资产' }).click();
  await page.getByText('结算页回归脚本', { exact: true }).first().waitFor();
  await page.screenshot({ path: path.join(outputDir, 'workbench-script-assets-mobile.png'), fullPage: true });
  const horizontalOverflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  const bodyText = (await page.locator('body').innerText()).trim();
  await fs.writeFile(path.join(outputDir, 'workbench-mobile.json'), JSON.stringify({ bodyText: bodyText.slice(0, 3000), horizontalOverflow }, null, 2), 'utf8');
  if (!bodyText.includes('导入脚本') || !bodyText.includes('结算页回归脚本') || horizontalOverflow) process.exitCode = 1;
} finally {
  await browser.close();
}
