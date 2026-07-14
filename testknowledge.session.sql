-- ============================================================
-- SmartTestPlatform schema migration (PostgreSQL)
-- Target DB: testknowledge
-- Run this against the deployed PostgreSQL instance if dashboard / testcase review
-- or RAG evaluation endpoints fail with "column does not exist" / "relation does not exist".
-- ============================================================

-- ------------------------------------------------------------
-- 0. Create referenced tables first (before adding FK columns).
-- ------------------------------------------------------------

-- test_case_rule_templates: reusable generation rules.
CREATE TABLE IF NOT EXISTS test_case_rule_templates (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description VARCHAR(500),
    file_name VARCHAR(255) NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    file_size INTEGER NOT NULL DEFAULT 0,
    content TEXT,
    visibility VARCHAR(20) NOT NULL DEFAULT 'private',
    created_by INTEGER REFERENCES users(id),
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_rule_templates_created_by ON test_case_rule_templates(created_by);
CREATE INDEX IF NOT EXISTS idx_rule_templates_visibility ON test_case_rule_templates(visibility);
CREATE INDEX IF NOT EXISTS idx_rule_templates_active_visibility ON test_case_rule_templates(is_active, visibility);

-- test_case_skills: reusable testing skills injected into prompts.
CREATE TABLE IF NOT EXISTS test_case_skills (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description VARCHAR(500),
    category VARCHAR(50) NOT NULL DEFAULT 'general',
    content TEXT NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    is_system BOOLEAN DEFAULT FALSE,
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_test_case_skills_category ON test_case_skills(category);
CREATE INDEX IF NOT EXISTS idx_test_case_skills_active ON test_case_skills(is_active);
CREATE INDEX IF NOT EXISTS idx_test_case_skills_system ON test_case_skills(is_system);

-- RAG evaluation tables.
CREATE TABLE IF NOT EXISTS rag_eval_datasets (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description VARCHAR(1000),
    document_ids JSON,
    queries JSON NOT NULL DEFAULT '[]',
    file_path VARCHAR(500),
    version VARCHAR(20) DEFAULT '1.0',
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_rag_eval_datasets_created_by ON rag_eval_datasets(created_by);
CREATE INDEX IF NOT EXISTS idx_rag_eval_datasets_created_at ON rag_eval_datasets(created_at);

CREATE TABLE IF NOT EXISTS rag_eval_runs (
    id SERIAL PRIMARY KEY,
    dataset_id INTEGER REFERENCES rag_eval_datasets(id) ON DELETE CASCADE NOT NULL,
    name VARCHAR(255),
    strategies JSON NOT NULL DEFAULT '[]',
    k_values JSON NOT NULL DEFAULT '[]',
    metrics JSON NOT NULL DEFAULT '{}',
    raw_results JSON,
    status VARCHAR(50) DEFAULT 'completed',
    error_message TEXT,
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_rag_eval_runs_dataset_id ON rag_eval_runs(dataset_id);
CREATE INDEX IF NOT EXISTS idx_rag_eval_runs_created_by ON rag_eval_runs(created_by);
CREATE INDEX IF NOT EXISTS idx_rag_eval_runs_created_at ON rag_eval_runs(created_at);

-- Auto-test reports.
CREATE TABLE IF NOT EXISTS auto_test_reports (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    source VARCHAR(50) NOT NULL,
    source_path VARCHAR(500),
    status VARCHAR(50) DEFAULT 'pending',
    total INTEGER DEFAULT 0,
    passed INTEGER DEFAULT 0,
    failed INTEGER DEFAULT 0,
    skipped INTEGER DEFAULT 0,
    scripts_path VARCHAR(500),
    report_path VARCHAR(500),
    report_md_path VARCHAR(500),
    error_message TEXT,
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_auto_test_reports_status ON auto_test_reports(status);
CREATE INDEX IF NOT EXISTS idx_auto_test_reports_created_by ON auto_test_reports(created_by);

-- LLM usage tracking.
CREATE TABLE IF NOT EXISTS llm_usages (
    id SERIAL PRIMARY KEY,
    outline_id INTEGER REFERENCES test_case_outlines(id),
    scene_index INTEGER,
    request_type VARCHAR(50) NOT NULL,
    model VARCHAR(100) NOT NULL,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    latency_ms INTEGER DEFAULT 0,
    cost_usd INTEGER,
    status VARCHAR(50) DEFAULT 'success',
    error_message TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_llm_usages_outline_id ON llm_usages(outline_id);
CREATE INDEX IF NOT EXISTS idx_llm_usages_request_type ON llm_usages(request_type);
CREATE INDEX IF NOT EXISTS idx_llm_usages_created_at ON llm_usages(created_at);

-- ------------------------------------------------------------
-- 1. test_case_outlines: fields added for batch generation,
--    progress tracking, review workflow, experiment tracking.
-- ------------------------------------------------------------
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS content TEXT;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS supplement TEXT;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS result_file_path VARCHAR(500);
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS error_message TEXT;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS total_scenes INTEGER DEFAULT 0;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS generated_count INTEGER DEFAULT 0;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS processed_scenes INTEGER DEFAULT 0;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS download_count INTEGER DEFAULT 0;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS category_ids JSON;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS use_rag BOOLEAN DEFAULT FALSE;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS rule_template_id INTEGER REFERENCES test_case_rule_templates(id);
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS skill_ids JSON;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS scenes JSON;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS approval_status VARCHAR(50) DEFAULT 'pending_review';
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS reviewed_by INTEGER REFERENCES users(id);
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMP;
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS experiment_id VARCHAR(100);
ALTER TABLE test_case_outlines ADD COLUMN IF NOT EXISTS generation_version VARCHAR(50);

CREATE INDEX IF NOT EXISTS idx_test_case_outlines_experiment_id ON test_case_outlines(experiment_id);

-- ------------------------------------------------------------
-- 2. test_cases: fields added for scene matching, approval,
--    and experiment tracking.
-- ------------------------------------------------------------
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS scene_index INTEGER;
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS match_status VARCHAR(50) DEFAULT 'unmatched';
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS matched_by VARCHAR(50) DEFAULT 'ai';
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS approval_status VARCHAR(50) DEFAULT 'pending';
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS experiment_id VARCHAR(100);
ALTER TABLE test_cases ADD COLUMN IF NOT EXISTS generation_version VARCHAR(50);

CREATE INDEX IF NOT EXISTS idx_test_cases_outline_scene ON test_cases(outline_id, scene_index);
CREATE INDEX IF NOT EXISTS idx_test_cases_approval ON test_cases(approval_status);
CREATE INDEX IF NOT EXISTS idx_test_cases_match ON test_cases(match_status);
CREATE INDEX IF NOT EXISTS idx_test_cases_experiment_id ON test_cases(experiment_id);

-- ------------------------------------------------------------
-- 3. users: default rule template preference.
-- ------------------------------------------------------------
ALTER TABLE users ADD COLUMN IF NOT EXISTS default_rule_template_id INTEGER REFERENCES test_case_rule_templates(id);
