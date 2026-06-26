# 数据库迁移说明

项目当前使用 SQLAlchemy `Base.metadata.create_all()` 自动建表，没有使用 Alembic。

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
