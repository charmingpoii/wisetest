# 自动化接入与使用

项目内入口：自动化测试 → 接口自动化 / UI 自动化 / 压力测试。功能用例生成独立采用“需求与 RAG → 大纲草稿 → 编辑确认 → 生成用例”。

## Postman CLI 与云集合

本机已可运行 Postman CLI。当前终端若找不到命令，使用 `scripts/run_postman_smoke.ps1`；脚本同时识别 PATH 与 Windows npm 全局目录。集合保存在 `postman/collections/platform-smoke.postman_collection.json`，默认只检查平台健康和未授权执行边界。`-BaseUrl` 可指定授权的平台入口，不需要云工作区登录。

云资源另需 `postman login`。项目内云导入通过服务端 Postman MCP，不读取宿主 CLI 登录文件：在 `backend/.env` 配置 `AUTOMATION_POSTMAN_API_KEY` 和逗号分隔的 `AUTOMATION_POSTMAN_COLLECTION_UIDS` 后重建 backend，在接口工作台填写白名单 Collection UID 导入。只保留接口路径、方法及参数名，移除认证、值、请求体、示例和可执行脚本；所需参数和断言应在工作台补齐。此入口不承诺直接执行所有 Postman 脚本。

## k6 并发测试

```powershell
$env:DOCKER_GID='0'
docker compose -f docker-compose.yml -f docker-compose.automation.yml up -d --build backend frontend worker-testcases automation-k6
```

管理员进入压力测试页，选择目标、VU、请求总数及 P95/错误率上限。默认仅平台健康接口，3 次性能冒烟另保留。未完成指定请求量、超过阈值或状态错误均不会通过；结果记录于负载测试历史。

业务目标配置 `backend/.env` 中的 `AUTOMATION_K6_TARGETS`，格式为 JSON 数组，每项包含 `id`、`name`、`url`、`expected_status`。固定 URL 不接受用户名密码、查询串或片段。k6 默认处于内部网络，需由部署管理员配置业务目标网络可达性；更改配置后重建 backend。不支持调用方提交任意脚本、任意 URL 或认证头；需要登录的复杂业务负载应另行设计环境密钥注入。

## 开发助手 MCP

本机已注册 `cc-test-automation`。新助手会话加载最新版工具；已有会话可能需要重启连接。其他机器在安装 frontend 依赖后注册：

```powershell
codex mcp add cc-test-automation -- node D:/CC/CC-TEST/frontend/ui-runner/automation-assistant.mjs
```

固定访问 `http://127.0.0.1:8080`。健康和登录页冒烟无需平台登录；其余工具从运行助手的环境读取短期平台令牌 `CC_TEST_MCP_ACCESS_TOKEN`，不把令牌写进仓库或示例配置。k6/Postman 工具需管理员，项目运行与查询依现有平台权限校验。

| 工具 | 用途 |
| --- | --- |
| `api_health` | 平台健康 |
| `postman_connection` | 服务端 Postman MCP 连接检查 |
| `performance_smoke` | 3 次健康冒烟 |
| `performance_load` | 固定默认目标，2 VU/20 次，P95 ≤ 1000 ms、无错误 |
| `ui_login_smoke` | Playwright MCP 读取本机登录页面 |
| `api_project_run` / `api_project_status` | 提交预先指定的 API 项目执行 / 查询本进程最近提交的执行 |
| `ui_script_run` / `ui_script_status` | 提交预先指定的已批准 UI 版本执行 / 查询本进程最近提交的执行 |

运行 API 项目前设置 `CC_TEST_MCP_API_PROJECT_ID`、`CC_TEST_MCP_API_VERSION_ID`、`CC_TEST_MCP_API_ENVIRONMENT_ID`。运行 UI 项目前设置 `CC_TEST_MCP_UI_ASSET_ID`、`CC_TEST_MCP_UI_VERSION_ID`、`CC_TEST_MCP_UI_ENVIRONMENT_ID`。均为平台实际资源 ID，调用方不能传参覆盖。每次固定 120 秒，UI 不自动重试；源码/依赖及网络继续由平台沙箱控制，UI 批准步骤继续执行。操作员应指定已获授权的测试场景，执行可触发场景本身的业务操作。

复验 MCP：`npm --prefix frontend run test:ui-runner`。协议自动测试使用受控 API 替身；真实执行证据另见验收报告，二者不可混称。
