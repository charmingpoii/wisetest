"""Create repeatable UI demos through the real APIs, builds and isolated runs.

python scripts/seed_ui_demo.py --api-base http://127.0.0.1:8000
Credentials: DEMO_USERNAME and DEMO_PASSWORD environment variables.
No synthetic passed runs, fake artifacts or promoted memories are inserted.
"""
import argparse
import io
import json
import os
from pathlib import Path
import time
import zipfile

import httpx


def emit(phase, **values):
    print(json.dumps({"phase": phase, **values}, ensure_ascii=True), flush=True)


class Demo:
    def __init__(self, base):
        self.client = httpx.Client(base_url=base, timeout=180)
        login = self.api("POST", "/auth/login", json={"username": os.environ.get("DEMO_USERNAME", "admin"), "password": os.environ.get("DEMO_PASSWORD", "admin123")})
        self.client.headers["Authorization"] = "Bearer " + login["token"]["access_token"]
        self.summary = {}

    def api(self, method, path, **kwargs):
        result = self.client.request(method, path, **kwargs)
        if result.status_code >= 400:
            raise RuntimeError(f"{method} {path}: HTTP {result.status_code} {result.text[:600]}")
        return result.json()["data"]

    def wait(self, path, done, failed=(), timeout=420):
        deadline = time.monotonic() + timeout
        previous = None
        while time.monotonic() < deadline:
            value = self.api("GET", path)
            state = value["versions"][-1]["status"] if "versions" in value else value.get("status")
            if state != previous:
                emit("waiting", path=path, status=state)
                previous = state
            if state in failed:
                raise RuntimeError(f"{path} ended as {state}")
            if state in done:
                return value
            time.sleep(2)
        raise RuntimeError(f"Timeout waiting for {path}")

    def import_asset(self, name, content, filename, **fields):
        existing = self.api("GET", "/ui-test/script-assets", params={"limit": 100})["items"]
        found = next((item for item in existing if item["name"] == name), None)
        if found:
            return found
        return self.api("POST", "/ui-test/script-assets/import", data={"name": name, **fields}, files={"file": (filename, content, "application/octet-stream")})

    def build_approve(self, asset):
        aid = asset["id"]
        version = asset["versions"][-1]
        path = f"/ui-test/script-assets/{aid}/versions/{version['id']}"
        if version["status"] in {"draft", "build_failed"}:
            self.api("POST", path + "/build")
            asset = self.wait(f"/ui-test/script-assets/{aid}", {"review_pending", "approved"}, {"build_failed"})
        if asset["versions"][-1]["status"] != "approved":
            self.api("POST", path + "/approval", json={"decision": "approved"})
        return self.api("GET", f"/ui-test/script-assets/{aid}")

    def run_script(self, asset, env):
        aid, vid = asset["id"], asset["versions"][-1]["id"]
        history = self.api("GET", f"/ui-test/script-assets/{aid}/execution-tasks")["items"]
        found = next((t for t in history if t["script_version_id"] == vid and t["status"] in {"passed", "failed"}), None)
        task = found or self.api("POST", f"/ui-test/script-assets/{aid}/versions/{vid}/execution-tasks", json={"environment_profile_id": env["id"], "timeout_seconds": 120, "retries": 0})
        task = self.wait(f"/ui-test/script-assets/{aid}/execution-tasks/{task['id']}", {"passed", "failed"}, {"infrastructure_error", "cancelled"})
        report = self.client.get(f"/ui-test/execution-tasks/{task['id']}/report")
        report.raise_for_status()
        self.summary[asset["name"]] = {"asset_id": aid, "version_id": vid, "task_id": task["id"], "status": task["status"], "aggregate": task["aggregate"], "report_bytes": len(report.content)}
        emit("executed", **self.summary[asset["name"]])
        return task

    def run(self, target, with_ai):
        envs = self.api("GET", "/ui-test/environments")["items"]
        env = next((item for item in envs if item["name"] == "DEMO · UI 离线演示环境"), None)
        if not env:
            env = self.api("POST", "/ui-test/environments", json={"name": "DEMO · UI 离线演示环境", "description": "脚本用 setContent 加载内置订单页面，无外部服务依赖；密钥为无敏感信息的演示值。", "variables": {"DEMO_USER": "demo", "BASE_URL": target}, "secrets": {"DEMO_TOKEN": "non-sensitive-demo-value"}, "allowed_hosts": ["example.com"]})
        fixture = self.client.get(target)
        fixture.raise_for_status()
        html = fixture.text
        if 'UI 自动化演示商店' not in html:
            raise RuntimeError("Demo fixture is not deployed")
        source = "import { test, expect } from '@playwright/test';\n" + "const html = " + json.dumps(html, ensure_ascii=False) + ";\n" + '''
test.beforeEach(async ({ page }) => { await page.setContent(html); });
async function login(page) {
  await page.getByLabel('用户名').fill(process.env.DEMO_USER || 'demo');
  await page.getByLabel('密码', { exact: true }).fill('demo123');
  await page.getByRole('button', { name: '登录', exact: true }).click();
}
test('登录成功', async ({ page }) => {
  await login(page);
  await expect(page.getByRole('heading', { name: '订单管理' })).toBeVisible();
});
test('错误密码提示', async ({ page }) => {
  await page.getByLabel('用户名').fill('demo');
  await page.getByLabel('密码', { exact: true }).fill('wrong');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await expect(page.getByRole('alert')).toHaveText('用户名或密码错误');
});
test('待支付筛选', async ({ page }) => {
  await login(page);
  await page.getByLabel('订单状态').selectOption('pending');
  await expect(page.locator('tbody tr')).toHaveCount(2);
});
test('订单搜索空状态', async ({ page }) => {
  await login(page);
  await page.getByLabel('搜索订单').fill('NOT-FOUND');
  await expect(page.getByText('暂无匹配订单')).toBeVisible();
});
'''
        # Multi-file imports stay draft so the UI can demonstrate file browsing and build review.
        bundle = io.BytesIO()
        with zipfile.ZipFile(bundle, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, value in {"package.json": '{"name":"ui-demo-project","version":"1.0.0"}', "package-lock.json": '{"name":"ui-demo-project","version":"1.0.0","lockfileVersion":3,"packages":{"":{"name":"ui-demo-project","version":"1.0.0"}}}', "tests/orders.spec.ts": source, "playwright.config.ts": "import { defineConfig } from '@playwright/test';\nexport default defineConfig({ testDir: './tests' });\n"}.items():
                archive.writestr(name, value)
        project = self.import_asset("DEMO · 多文件项目（待构建）", bundle.getvalue(), "orders.zip", entrypoint="tests/orders.spec.ts", config_path="playwright.config.ts")
        evidence = Path('uploads/ui-demo-evidence')
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / 'orders.zip').write_bytes(bundle.getvalue())
        (evidence / 'orders.spec.ts').write_text(source, encoding='utf-8')
        self.summary['project_asset_id'] = project['id']
        asset = self.import_asset("DEMO · 订单回归与修复", source.replace('toHaveCount(2)', 'toHaveCount(3)').encode(), "orders.spec.ts")
        asset = self.build_approve(asset)
        self.run_script(asset, env)
        if len(asset['versions']) == 1:
            v = asset['versions'][-1]
            asset = self.api("POST", f"/ui-test/script-assets/{asset['id']}/versions/{v['id']}/changesets", json={"expected_source_hash": v['source_hash'], "description": "演示在线编辑：修正待支付订单数量，从 3 改为 2", "changes": [{"path": "orders.spec.ts", "content": source}]})
            asset = self.build_approve(asset)
        task = self.run_script(asset, env)
        if task['status'] != 'passed':
            raise RuntimeError('The corrected demo must pass before proceeding')
        schedules = self.api("GET", "/ui-test/schedules")["items"]
        if not any(s['name'] == 'DEMO · 每晚订单回归（默认暂停）' for s in schedules):
            self.api("POST", f"/ui-test/script-assets/{asset['id']}/versions/{asset['versions'][-1]['id']}/schedules", json={"name": "DEMO · 每晚订单回归（默认暂停）", "environment_profile_id": env['id'], "timeout_seconds": 120, "retries": 0, "schedule": "0 23 * * *", "timezone": "Asia/Shanghai", "enabled": False, "recipients": []})
        scenarios = self.api("GET", "/ui-test/scenarios")["items"]
        scenario = next((s for s in scenarios if s['name'] == 'DEMO · 商店截图基线'), None)
        if not scenario:
            scenario = self.api("POST", "/ui-test/scenarios", json={"name": "DEMO · 商店截图基线", "url": target, "scenario_description": "等待 networkidle", "recipients": []})
        if not scenario['cases']:
            self.api("POST", f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
            scenario = self.wait(f"/ui-test/scenarios/{scenario['id']}", {"review_pending", "approved"}, {"generation_failed"})
        ids = [c['versions'][-1]['id'] for c in scenario['cases']]
        self.api("POST", f"/ui-test/scenarios/{scenario['id']}/approve", json={"case_version_ids": ids})
        task = self.api("POST", "/ui-test/execution-tasks", json={"scenario_id": scenario['id'], "name": "DEMO · 截图候选（待人工确认）", "case_version_ids": ids, "notify": False, "recipients": []})
        task = self.wait(f"/ui-test/execution-tasks/{task['id']}", {"passed", "baseline_pending", "failed"}, {"infrastructure_error"})
        self.summary['scenario'] = {"id": scenario['id'], "task_id": task['id'], "status": task['status']}
        if with_ai:
            v = asset['versions'][-1]
            try:
                proposal = self.api("POST", f"/ui-test/script-assets/{asset['id']}/versions/{v['id']}/ai-changes", json={"prompt": "保留现有测试。只增加一个退出登录用例：调用 login(page)，点击退出登录，断言演示登录标题可见。不要修改 HTML，不使用外部网络。"})
                (evidence / 'ai-proposal.json').write_text(json.dumps(proposal, ensure_ascii=False, indent=2), encoding='utf-8')
                self.summary['ai'] = {"status": "proposal_ready_awaiting_user_confirmation", "files": [c['path'] for c in proposal['changes']], "memories_used": proposal['memories_used']}
            except (RuntimeError, httpx.HTTPError) as exc:
                self.summary['ai'] = {"status": "unavailable", "error": str(exc)[:400]}
            ai_scenario = next((s for s in scenarios if s['name'] == 'DEMO · AI 探索登录流程'), None)
            if not ai_scenario:
                ai_scenario = self.api("POST", "/ui-test/scenarios", json={"name": "DEMO · AI 探索登录流程", "url": target, "scenario_description": "只生成一个完整用例：用户名输入 demo，密码输入 demo123，点击登录，确认订单管理标题可见。使用当前页面提供的固定演示数据。", "recipients": []})
            if not ai_scenario['cases']:
                self.api("POST", f"/ui-test/scenarios/{ai_scenario['id']}/generations", json={"generator": "deepseek"})
                try:
                    ai_scenario = self.wait(f"/ui-test/scenarios/{ai_scenario['id']}", {'review_pending', 'approved'}, {'generation_failed'}, timeout=420)
                except RuntimeError as exc:
                    self.summary['ai_generation_error'] = str(exc)
            self.summary['ai_scenario_id'] = ai_scenario['id']
        self.summary['environment_id'] = env['id']
        self.summary['growth'] = 'Awaiting human evaluation in UI; no synthetic memory promoted'
        (evidence / 'summary.json').write_text(json.dumps(self.summary, ensure_ascii=False, indent=2), encoding='utf-8')
        emit("completed", **self.summary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api-base', default='http://127.0.0.1:8000')
    parser.add_argument('--target-url', default='http://frontend/demos/ui-orders.html')
    parser.add_argument('--with-ai', action='store_true')
    args = parser.parse_args()
    demo = Demo(args.api_base)
    try:
        demo.run(args.target_url, args.with_ai)
    finally:
        demo.client.close()
