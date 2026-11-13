# Delivery Acceptance Matrix

Complete the rows that apply to the current change. Keep this matrix with the task evidence; it is not a substitute for automated tests.

## Release identity

| Item | Evidence |
| --- | --- |
| Git revision | `git rev-parse HEAD` |
| Worktree changes | `git status --short` |
| Build command and result | typecheck/build output |
| Image/container digest and created time | `docker inspect` output |
| Design preview URL | approved visual baseline; never silently repurpose its port |
| Application URL(s) | exact deployed URLs opened by the user |
| API URL | exact backend checked by the application proxy |

## User-visible structure

For each affected route, record the expected page title, navigation entry, tabs, and critical actions. A disabled placeholder or a different page with a similar title does not satisfy the row.

| Route | Navigation | Required tabs/sections | Critical actions |
| --- | --- | --- | --- |
| `/auto-test/projects` | 自动化测试 / 接口自动化 | 脚本、场景、资产、定时任务 | 导入、在线编辑、AI 修改、执行 |
| `/auto-test/ui` | 自动化测试 / UI 自动化 | 场景用例、脚本资产、定时任务 | 生成、审批、执行、报告 |
| `/auto-test/load` | 自动化测试 / 压力测试 | 规划说明、执行器适配、资产/治理/结果模型 | 明确标记规划中；不得作为 UI 自动化页签 |

Adjust this table when the approved design changes. Do not silently move a feature to another module.

## Live checks

- Request every documented URL and record its role, status, and body hash.
- Only equivalent deployed application URLs must have the same body hash and asset entrypoint.
- Compare a design preview to the implementation using required navigation, layout regions, tabs, and actions; their HTML hashes are expected to differ.
- Request the backend health/readiness endpoint and record the response.
- Confirm the frontend's `/api` proxy reaches the same backend that was checked.
- Load the real route in a browser and assert no uncaught console error, horizontal overflow, or missing required tab/action.
- If Playwright cannot launch because a browser binary is absent, record the exact error and leave browser acceptance as pending.

## Failure policy

Stop the acceptance claim when any of these occur:

- The source revision is newer than the serving image and no rebuild was performed.
- A documented port is closed, serves a different body hash, or points to an unknown process.
- A design-preview port was repurposed as an application port or vice versa.
- The requested tab/action is absent, disabled as a placeholder, or only present in source but not in the live page.
- The backend is unhealthy or the frontend proxy targets a different backend.
- A required browser check was skipped without an explicit test gap.
