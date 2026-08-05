# Docker 部署验收

## 本地验收

1. 保留 `backend/.env` 中现有的 LLM 和 Embedding 配置。
2. 在项目根目录创建 `.env`，至少设置：

```dotenv
POSTGRES_PASSWORD=请设置数据库密码
APP_ENV=development
INSTALL_ML_RERANKER=false
```

3. 首次使用全新数据库启动：

```powershell
docker compose up -d --build
docker compose ps
```

4. 检查服务：

```powershell
Invoke-RestMethod http://localhost:18000/health
Invoke-RestMethod http://localhost:18000/ready
```

`/ready` 应返回最新迁移版本、`worker.online=true`，并显示任务数量。前端地址为 `http://localhost:8080`。

默认镜像不安装大型 PyTorch/CrossEncoder 依赖，当前默认 `RETRIEVAL_STRATEGY=dense` 不受影响。仅在使用本地 CrossEncoder 重排时设置 `INSTALL_ML_RERANKER=true` 后重新构建。

科研模式使用独立覆盖文件，模型会缓存到 `backend_data` 卷：

```powershell
docker compose -f docker-compose.yml -f docker-compose.research.yml up -d --build
```

该模式启用 `dense_rerank + cross_encoder`，用于 RAG 策略对比和评估，不建议作为日常核心业务镜像。

## 已有 PostgreSQL 数据

先备份数据库。若数据库由旧版本应用创建且没有 `alembic_version` 表，确认表结构与当前模型一致后执行：

```powershell
docker compose up -d postgres
docker compose run --rm backend alembic stamp 20260716_0001
docker compose run --rm backend alembic upgrade head
docker compose up -d --build
```

不要对空数据库执行 `stamp`；空数据库直接执行正常启动，由 Alembic 创建完整结构。

## 生产模式

根目录 `.env` 需要额外设置：

```dotenv
APP_ENV=production
POSTGRES_PASSWORD=强数据库密码
SECRET_KEY=至少32位随机字符串
INITIAL_ADMIN_PASSWORD=首次管理员强密码
CORS_ORIGINS=["https://your-domain.example"]
```

启动命令：

```powershell
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

生产模式会拒绝默认密钥、默认管理员密码、进程内后台任务和生成代码执行。

## 核心验收场景

- 登录后菜单和直接 URL 均受权限控制。
- 上传超大文件、可执行文件或带路径的文件名会被拒绝或安全重命名。
- 创建测试大纲后，`worker` 消费任务，Agent 日志和进度持续更新。
- 重启 `worker` 后，未完成任务能够通过租约重新领取。
- 自动化测试上传 OpenAPI JSON 后立即返回，脚本在后台生成并可下载。
- `docker compose logs -f backend worker` 中没有迁移、数据库或 Chroma 路径错误。
