# 后端接口测试说明

## 测试结构

```
backend/tests/
├── conftest.py              # 全局 fixtures：mock RAGService、内存 SQLite、TestClient、token
├── fixtures/                # 测试 fixture 文件
│   └── openapi.json         # 导出的 FastAPI OpenAPI 规范
├── integration/api/         # API 集成测试
│   ├── test_auth_api.py
│   ├── test_users_api.py
│   ├── test_roles_api.py
│   ├── test_documents_api.py
│   ├── test_testcases_api.py
│   ├── test_auto_test_api.py
│   └── test_smoke.py
└── generated/api/           # AI 生成的测试脚本（不提交到 git）
```

## 本地运行测试

当前项目依赖锁定在 Python 3.11。如果你本地是 Python 3.13，直接 `pip install -r requirements.txt` 可能会因为 `numpy/chromadb` 编译失败。

推荐在 Docker 中运行：

```bash
# 运行全部测试
docker compose -f docker-compose.test.yml up --build backend-test

# 进入测试容器交互式运行
docker compose -f docker-compose.test.yml --profile shell run --rm backend-test-shell
# 容器内
python -m pytest tests/integration/api -v
```

如果你本地已经是 Python 3.11 且依赖已安装：

```bash
cd backend
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest tests -q
```

## AI 生成测试脚本

```bash
# 先启动后端服务，然后执行
cd backend
python scripts/generate_api_tests.py \
  --openapi http://localhost:8000/openapi.json \
  --out tests/generated/api

# 运行生成的测试
python -m pytest tests/generated/api -v
```

生成的脚本默认不入库，请人工 review 后再决定是否纳入回归套件。

## 测试设计原则

1. **外部服务全部 Mock**：`conftest.py` 在导入期就把 `RAGService`、`langchain`、`chromadb`、`openai` 等模块替换为 mock，测试不会调用真实 LLM/向量库。
2. **SQLite 内存数据库**：每个测试函数使用独立的内存数据库，通过 `StaticPool` 保证多线程安全。
3. **BackgroundTasks 走同一数据库**：`client` fixture 会 monkeypatch 全局 `engine` 和 `SessionLocal`，确保后台任务与测试请求共享同一个 SQLite 连接。
4. **超级管理员 token fixture**：`authorized_client` 自动完成登录并注入 Authorization header。
