# 数据库迁移说明

## 2026-07-16：启用 Alembic 与持久后台任务

- 新数据库：在 `backend` 目录执行 `alembic upgrade head`。
- 已有数据库：先备份并核对现有结构，再执行 `alembic stamp 20260716_0001` 和 `alembic upgrade head`。
- `20260716_0002` 会创建 `background_jobs`，并增加文档、大纲和测试用例统计索引。
- 生产容器会在 API 启动前自动执行迁移；`/ready` 用于检查数据库版本是否为最新。
- 后台任务由 `python -m app.worker` 处理，生产环境必须保持 `BACKGROUND_JOBS_INLINE=false`。
- `20260716_0003` 增加活动任务去重键和 worker 心跳表，`/ready` 会报告 worker 与任务状态。

项目当前使用 SQLAlchemy `Base.metadata.create_all()` 自动建表，没有使用 Alembic。

## 2024-07-09：新增 experiment_id / generation_version 实验追踪字段

为支持 AI Agent + RAG 研究的实验可复现性，测试大纲表与测试用例表新增以下字段：

- `experiment_id`：实验标识，用于区分不同检索策略 / Agent 配置 / 生成条件的批次。
- `generation_version`：生成版本，如 `v1.0-dense`、`v2.0-multi-agent`，便于追踪 prompt / 模型 / 策略迭代。

### 新部署
直接启动后端，`Base.metadata.create_all()` 自动创建字段。

### 已有数据库（PostgreSQL）
```sql
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS experiment_id VARCHAR(100);
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS generation_version VARCHAR(50);
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS experiment_id VARCHAR(100);
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS generation_version VARCHAR(50);

CREATE INDEX IF NOT EXISTS idx_test_case_outlines_experiment_id ON test_case_outlines(experiment_id);
CREATE INDEX IF NOT EXISTS idx_test_cases_experiment_id ON test_cases(experiment_id);
```

### 已有数据库（SQLite）
```sql
ALTER TABLE test_case_outlines ADD COLUMN experiment_id VARCHAR(100);
ALTER TABLE test_case_outlines ADD COLUMN generation_version VARCHAR(50);
ALTER TABLE test_cases ADD COLUMN experiment_id VARCHAR(100);
ALTER TABLE test_cases ADD COLUMN generation_version VARCHAR(50);
```

### 说明
- 两个字段均为可选（nullable），不影响现有数据。
- 后续在 `testcase_service.py` 中生成用例时，可将当前实验条件写入这两个字段。

## 2024-06-30：新增 download_count 字段（测试用例下载率指标）

测试大纲表新增 `download_count`，用于统计每个大纲生成的 Excel 被下载次数，支撑看板「测试用例下载率」指标。

### 新部署
直接启动后端，`Base.metadata.create_all()` 自动创建字段。

### 已有数据库（PostgreSQL）
```sql
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS download_count INTEGER DEFAULT 0;
```

### 已有数据库（SQLite）
```sql
ALTER TABLE test_case_outlines ADD COLUMN download_count INTEGER DEFAULT 0;
```

## 2024-07-10：新增 wiki_pages / wiki_links 表（结构化 Wiki 知识库）

为支持基于 `otherfile/wikidesign.md` 的结构化 Wiki 知识库，新增以下表：

- `wiki_pages`：Wiki 页面（source / entity / concept / comparison / index / log）
- `wiki_links`：Wiki 页面间的 `[[...]]` 内部链接

### 新部署
直接启动后端，`Base.metadata.create_all()` 自动创建表。

### 已有数据库（PostgreSQL）
```sql
CREATE TABLE IF NOT EXISTS wiki_pages (
    id SERIAL PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    slug VARCHAR(255) NOT NULL UNIQUE,
    type VARCHAR(50) NOT NULL,
    path VARCHAR(500) NOT NULL UNIQUE,
    content TEXT,
    tags JSON DEFAULT '[]',
    sources JSON DEFAULT '[]',
    frontmatter JSON DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_wiki_pages_type ON wiki_pages(type);
CREATE INDEX IF NOT EXISTS idx_wiki_pages_path ON wiki_pages(path);

CREATE TABLE IF NOT EXISTS wiki_links (
    id SERIAL PRIMARY KEY,
    source_id INTEGER REFERENCES wiki_pages(id) ON DELETE CASCADE NOT NULL,
    target_id INTEGER REFERENCES wiki_pages(id) ON DELETE CASCADE,
    target_title VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_wiki_links_source_id ON wiki_links(source_id);
CREATE INDEX IF NOT EXISTS idx_wiki_links_target_id ON wiki_links(target_id);
```

### 已有数据库（SQLite）
```sql
CREATE TABLE IF NOT EXISTS wiki_pages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title VARCHAR(255) NOT NULL,
    slug VARCHAR(255) NOT NULL UNIQUE,
    type VARCHAR(50) NOT NULL,
    path VARCHAR(500) NOT NULL UNIQUE,
    content TEXT,
    tags JSON DEFAULT '[]',
    sources JSON DEFAULT '[]',
    frontmatter JSON DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_wiki_pages_type ON wiki_pages(type);
CREATE INDEX IF NOT EXISTS idx_wiki_pages_path ON wiki_pages(path);

CREATE TABLE IF NOT EXISTS wiki_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER REFERENCES wiki_pages(id) ON DELETE CASCADE NOT NULL,
    target_id INTEGER REFERENCES wiki_pages(id) ON DELETE CASCADE,
    target_title VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_wiki_links_source_id ON wiki_links(source_id);
CREATE INDEX IF NOT EXISTS idx_wiki_links_target_id ON wiki_links(target_id);
```

## 2024-07-09：新增 documents 表 Wiki 字段

为支持 Wiki 知识库功能，文档表新增以下字段：

- `wiki_content`：解析后的 Markdown 内容
- `wiki_status`：Wiki 转换状态（pending / processing / completed / failed）
- `wiki_error_message`：转换失败时的错误信息

### 新部署
直接启动后端，`Base.metadata.create_all()` 自动创建字段。

### 已有数据库（PostgreSQL）
```sql
ALTER TABLE documents ADD COLUMN IF NOT EXISTS wiki_content TEXT;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS wiki_status VARCHAR(50) DEFAULT 'pending';
ALTER TABLE documents ADD COLUMN IF NOT EXISTS wiki_error_message TEXT;

CREATE INDEX IF NOT EXISTS idx_documents_wiki_status ON documents(wiki_status);
```

### 已有数据库（SQLite）
```sql
ALTER TABLE documents ADD COLUMN wiki_content TEXT;
ALTER TABLE documents ADD COLUMN wiki_status VARCHAR(50) DEFAULT 'pending';
ALTER TABLE documents ADD COLUMN wiki_error_message TEXT;
```

## 2024-07-09：新增 experiment_id / generation_version 实验追踪字段

（已有内容保留）

## 2024-06-30：新增 total_scenes / generated_count 字段（测试大纲场景统计）

测试大纲表新增 `total_scenes` 与 `generated_count`，分别记录大纲解析出的测试点总数和已生成用例数，用于看板「测试点覆盖率」等指标。

### 新部署
直接启动后端，`Base.metadata.create_all()` 自动创建字段。

### 已有数据库（PostgreSQL）
```sql
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS total_scenes INTEGER DEFAULT 0;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS generated_count INTEGER DEFAULT 0;
```

### 已有数据库（SQLite）
```sql
ALTER TABLE test_case_outlines ADD COLUMN total_scenes INTEGER DEFAULT 0;
ALTER TABLE test_case_outlines ADD COLUMN generated_count INTEGER DEFAULT 0;
```

## 2024-06-30：新增 processed_scenes 字段（进度口径修正）

测试大纲表新增 `processed_scenes`，记录已处理的场景数（与 `total_scenes` 同口径），用于生成进度展示避免超过 100%。

### 新部署
直接启动后端，`Base.metadata.create_all()` 自动创建字段。

### 已有数据库（PostgreSQL）
```sql
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS processed_scenes INTEGER DEFAULT 0;
```

### 已有数据库（SQLite）
```sql
ALTER TABLE test_case_outlines ADD COLUMN processed_scenes INTEGER DEFAULT 0;
```

## 2024-06-23：新增 test_case_skills 表与 skill_ids 字段

### 新部署
直接启动后端服务即可，`Base.metadata.create_all()` 会自动创建新表和字段。

### 已有数据库（PostgreSQL）
请执行以下 SQL：

```sql
-- 创建测试技能表
CREATE TABLE IF NOT EXISTS test_case_skills (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description VARCHAR(500),
    category VARCHAR(50) NOT NULL DEFAULT 'general',
    content TEXT NOT NULL,
    is_active BOOLEAN DEFAULT true,
    is_system BOOLEAN DEFAULT false,
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_test_case_skills_category ON test_case_skills(category);
CREATE INDEX IF NOT EXISTS idx_test_case_skills_active ON test_case_skills(is_active);
CREATE INDEX IF NOT EXISTS idx_test_case_skills_system ON test_case_skills(is_system);

-- 给测试大纲表增加技能 ID 列表字段
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS skill_ids JSON;
```

### 已有数据库（SQLite）
```sql
CREATE TABLE IF NOT EXISTS test_case_skills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name VARCHAR(255) NOT NULL,
    description VARCHAR(500),
    category VARCHAR(50) NOT NULL DEFAULT 'general',
    content TEXT NOT NULL,
    is_active BOOLEAN DEFAULT 1,
    is_system BOOLEAN DEFAULT 0,
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE test_case_outlines ADD COLUMN skill_ids JSON;
```

启动后端后，`init_data.py` 会自动初始化系统内置 skills。

## 2024-06-23：测试用例审批与大纲测试点匹配

### 新部署
直接启动后端，`Base.metadata.create_all()` 自动创建字段。

### 已有数据库（PostgreSQL）
```sql
-- 测试大纲表新增字段
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS scenes JSON;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS approval_status VARCHAR(50) DEFAULT 'pending_review';
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS reviewed_by INTEGER REFERENCES users(id);
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMP;

-- 测试用例表新增字段
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS scene_index INTEGER;
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS match_status VARCHAR(50) DEFAULT 'unmatched';
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS matched_by VARCHAR(50) DEFAULT 'ai';
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS approval_status VARCHAR(50) DEFAULT 'pending';

CREATE INDEX IF NOT EXISTS idx_test_cases_outline_scene ON test_cases(outline_id, scene_index);
CREATE INDEX IF NOT EXISTS idx_test_cases_approval ON test_cases(approval_status);
CREATE INDEX IF NOT EXISTS idx_test_cases_match ON test_cases(match_status);
```

### 已有数据库（SQLite）
```sql
ALTER TABLE test_case_outlines ADD COLUMN scenes JSON;
ALTER TABLE test_case_outlines ADD COLUMN approval_status VARCHAR(50) DEFAULT 'pending_review';
ALTER TABLE test_case_outlines ADD COLUMN reviewed_by INTEGER REFERENCES users(id);
ALTER TABLE test_case_outlines ADD COLUMN reviewed_at TIMESTAMP;

ALTER TABLE test_cases ADD COLUMN scene_index INTEGER;
ALTER TABLE test_cases ADD COLUMN match_status VARCHAR(50) DEFAULT 'unmatched';
ALTER TABLE test_cases ADD COLUMN matched_by VARCHAR(50) DEFAULT 'ai';
ALTER TABLE test_cases ADD COLUMN approval_status VARCHAR(50) DEFAULT 'pending';
```

### 历史数据说明
- 旧 outline 的 `scenes` 为 null：无法使用审批功能，可重新生成
- 旧 test_cases 记录的 `scene_index` 为 null：显示为未匹配，可手动匹配
# 2026-07-17：测试技能可见性

`test_case_skills` 新增 `visibility` 字段，支持 `private`、`public`、`system`。
历史系统技能迁移为 `system`，其他历史技能迁移为 `public`，保持原有共享行为。
新增 `skill:manage_system` 权限，用于管理系统级测试技能。

# 2026-07-20：内置规则与技能标记

执行：

```bash
alembic upgrade head
```

迁移 `20260720_0006` 为 `test_case_rule_templates` 和 `test_case_skills`
新增 `is_builtin` 字段，并将 `created_by IS NULL AND visibility = 'system'`
的历史记录回填为内置资源。内置资源保持只读；自定义 `system` 资源不受初始化覆盖。

规则模板创建、更新接口支持 multipart `content`，并与 `file` 互斥。在线内容仍按
Markdown 格式和 50KB 上限校验，并保存为受管文件。
