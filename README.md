# 🧪 智能测试平台

基于 **FastAPI + React + DeepSeek 大模型** 的企业级智能测试平台。

## ✨ 特性

- 🔐 **RBAC 权限管理**：用户-角色-权限模型，支持菜单级权限控制
- 📄 **多格式文档解析**：PDF、Word、TXT、Markdown
- 🧠 **DeepSeek 大模型**：支持 Ollama / vLLM / 云端 API 等 OpenAI 兼容接口
- 🔍 **向量检索**：基于 ChromaDB + Embedding 的语义检索
- 💬 **智能对话**：结合检索结果的智能问答，支持 Markdown 渲染
- 🐳 **Docker 一键部署**：前后端 + PostgreSQL 完整编排

## 🏗️ 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python 3.11, FastAPI, SQLAlchemy, PostgreSQL + pgvector, ChromaDB, LangChain |
| 前端 | React 18, TypeScript, Vite, Ant Design 5, Zustand |
| AI | DeepSeek, OpenAI Embedding API |

## 🚀 快速启动

### 方式一：Docker Compose（推荐）

```bash
docker-compose up --build
```

访问前端：`http://localhost`

访问后端 API 文档：`http://localhost:8000/docs`

### 方式二：本地开发

#### 1. 启动 PostgreSQL

确保本地有 PostgreSQL（建议 16+）并创建数据库：

```bash
createdb testknowledge
```

#### 2. 启动 Embedding 模型（Ollama）

```bash
ollama pull bge-m3
ollama serve
```

#### 3. 启动后端

```bash
cd backend
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

#### 4. 启动前端

```bash
cd frontend
npm install
npm run dev
```

访问：`http://localhost:5173`

## 🔑 默认账号

- **用户名**：`admin`
- **密码**：`admin123`

## 📁 项目结构

```
CC-TEST/
├── backend/                 # FastAPI 后端
│   ├── app/
│   │   ├── api/             # API 路由
│   │   ├── core/            # 配置、安全、依赖
│   │   ├── db/              # 数据库模型
│   │   ├── schemas/         # Pydantic 模型
│   │   ├── services/        # 业务逻辑
│   │   └── main.py          # 入口
│   ├── data/                # ChromaDB 数据
│   ├── uploads/             # 上传文件
│   └── requirements.txt
├── frontend/                # React 前端
│   ├── src/
│   │   ├── api/             # API 请求
│   │   ├── components/      # 组件
│   │   ├── pages/           # 页面
│   │   ├── router/          # 路由
│   │   └── stores/          # 状态管理
│   └── package.json
└── docker-compose.yml
```

## 🛡️ 权限说明

系统内置 3 个角色：

| 角色 | 说明 |
|------|------|
| super_admin | 超级管理员，拥有所有权限 |
| admin | 系统管理员，除删除角色外的所有权限 |
| user | 普通用户，仅可查看和对话 |

权限粒度控制到菜单和操作：
- `dashboard:view` - 看板查看
- `document:view/create/update/delete` - 文档管理
- `knowledge:view/chat` - 智能检索与对话
- `user:view/create/update/delete` - 用户管理
- `role:view/create/update/delete` - 角色权限

## ⚙️ 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| DATABASE_URL | PostgreSQL 连接地址 | postgresql://... |
| LLM_BASE_URL | LLM API 地址 | https://api.moonshot.cn/v1 |
| LLM_MODEL | 模型名称 | moonshot-v1-8k |
| EMBEDDING_BASE_URL | Embedding API 地址 | http://localhost:11434/v1 |
| EMBEDDING_MODEL | Embedding 模型 | bge-m3 |
| SECRET_KEY | JWT 密钥 | your-secret-key... |

## 📝 License

MIT
