from datetime import datetime
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, ForeignKey, JSON, Index
from sqlalchemy.orm import relationship

from app.db.base import Base


class Menu(Base):
    __tablename__ = "menus"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    path = Column(String(200), nullable=True)
    component = Column(String(200), nullable=True)
    icon = Column(String(100), nullable=True)
    parent_id = Column(Integer, ForeignKey("menus.id"), nullable=True)
    sort_order = Column(Integer, default=0)
    is_visible = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    children = relationship("Menu", backref="parent", remote_side=[id])
    permissions = relationship("Permission", back_populates="menu", cascade="all, delete-orphan")


class Permission(Base):
    __tablename__ = "permissions"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(100), unique=True, nullable=False, index=True)
    name = Column(String(100), nullable=False)
    description = Column(String(255), nullable=True)
    menu_id = Column(Integer, ForeignKey("menus.id"), nullable=True)
    action = Column(String(50), nullable=False)  # view, create, update, delete, export
    created_at = Column(DateTime, default=datetime.utcnow)

    menu = relationship("Menu", back_populates="permissions")
    roles = relationship("Role", secondary="role_permissions", back_populates="permissions")


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    description = Column(String(255), nullable=True)
    is_system = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    permissions = relationship("Permission", secondary="role_permissions", back_populates="roles")
    users = relationship("User", back_populates="role")


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id = Column(Integer, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
    permission_id = Column(Integer, ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(100), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=True)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(100), nullable=True)
    role_id = Column(Integer, ForeignKey("roles.id"), nullable=True)
    is_active = Column(Boolean, default=True)
    is_superuser = Column(Boolean, default=False)
    last_login = Column(DateTime, nullable=True)
    default_rule_template_id = Column(Integer, ForeignKey("test_case_rule_templates.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    role = relationship("Role", back_populates="users")
    default_rule_template = relationship("TestCaseRuleTemplate", foreign_keys=[default_rule_template_id])


class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    parent_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    children = relationship("Category", backref="parent", remote_side=[id])
    documents = relationship("Document", back_populates="category")


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    original_name = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_type = Column(String(50), nullable=False)
    file_size = Column(Integer, nullable=False)
    status = Column(String(50), default="pending")  # pending, processing, completed, failed
    chunk_count = Column(Integer, default=0)
    meta_info = Column(JSON, nullable=True)
    # Wiki 相关字段
    wiki_content = Column(Text, nullable=True)
    wiki_status = Column(String(50), default="pending")  # pending / processing / completed / failed
    wiki_error_message = Column(Text, nullable=True)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    category = relationship("Category", back_populates="documents")
    uploader = relationship("User")

    __table_args__ = (
        Index("idx_documents_category_status", "category_id", "status"),
        Index("idx_documents_wiki_status", "wiki_status"),
    )


class WikiPage(Base):
    __tablename__ = "wiki_pages"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    slug = Column(String(255), unique=True, nullable=False, index=True)
    type = Column(String(50), nullable=False, index=True)  # source / entity / concept / comparison / index / log
    path = Column(String(500), unique=True, nullable=False)
    content = Column(Text, nullable=True)
    tags = Column(JSON, nullable=True, default=list)
    sources = Column(JSON, nullable=True, default=list)  # document ids or URLs
    frontmatter = Column(JSON, nullable=True, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    outgoing_links = relationship("WikiLink", foreign_keys="WikiLink.source_id", back_populates="source", cascade="all, delete-orphan")
    incoming_links = relationship("WikiLink", foreign_keys="WikiLink.target_id", back_populates="target")

    __table_args__ = (
        Index("idx_wiki_pages_type", "type"),
        Index("idx_wiki_pages_path", "path"),
    )


class WikiLink(Base):
    __tablename__ = "wiki_links"

    id = Column(Integer, primary_key=True, index=True)
    source_id = Column(Integer, ForeignKey("wiki_pages.id", ondelete="CASCADE"), nullable=False)
    target_id = Column(Integer, ForeignKey("wiki_pages.id", ondelete="CASCADE"), nullable=True)
    target_title = Column(String(255), nullable=False)  # raw [[Title]] text
    created_at = Column(DateTime, default=datetime.utcnow)

    source = relationship("WikiPage", foreign_keys=[source_id], back_populates="outgoing_links")
    target = relationship("WikiPage", foreign_keys=[target_id], back_populates="incoming_links")

    __table_args__ = (
        Index("idx_wiki_links_source_id", "source_id"),
        Index("idx_wiki_links_target_id", "target_id"),
    )


class ChatHistory(Base):
    __tablename__ = "chat_histories"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    session_id = Column(String(100), nullable=False, index=True)
    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)
    sources = Column(JSON, nullable=True)
    model = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User")

    __table_args__ = (
        Index("idx_chat_user_session", "user_id", "session_id"),
    )


class TestCaseRuleTemplate(Base):
    __tablename__ = "test_case_rule_templates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(String(500), nullable=True)
    file_name = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_size = Column(Integer, nullable=False, default=0)
    content = Column(Text, nullable=True)
    visibility = Column(String(20), nullable=False, default="private")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        Index("idx_rule_templates_created_by", "created_by"),
        Index("idx_rule_templates_visibility", "visibility"),
        Index("idx_rule_templates_active_visibility", "is_active", "visibility"),
    )


class TestCaseSkill(Base):
    __tablename__ = "test_case_skills"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(String(500), nullable=True)
    category = Column(String(50), nullable=False, default="general")
    content = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True)
    is_system = Column(Boolean, default=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        Index("idx_test_case_skills_category", "category"),
        Index("idx_test_case_skills_active", "is_active"),
        Index("idx_test_case_skills_system", "is_system"),
    )


class RAGEvalDataset(Base):
    """RAG evaluation dataset with labeled query-chunk relevance."""

    __tablename__ = "rag_eval_datasets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(String(1000), nullable=True)
    # 关联的文档 ID 列表（JSON 数组）
    document_ids = Column(JSON, nullable=True)
    # 评测 query 列表，每个元素包含 query 与 relevant_chunks
    queries = Column(JSON, nullable=False, default=list)
    # 数据集文件路径（JSON 文件）
    file_path = Column(String(500), nullable=True)
    version = Column(String(20), default="1.0")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    creator = relationship("User", foreign_keys=[created_by])
    runs = relationship("RAGEvalRun", back_populates="dataset", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_rag_eval_datasets_created_by", "created_by"),
        Index("idx_rag_eval_datasets_created_at", "created_at"),
    )


class RAGEvalRun(Base):
    """Snapshot of a RAG evaluation run."""

    __tablename__ = "rag_eval_runs"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("rag_eval_datasets.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=True)
    # 参与对比的策略列表
    strategies = Column(JSON, nullable=False, default=list)
    # 评估的 K 值列表
    k_values = Column(JSON, nullable=False, default=list)
    # 每个策略的指标（JSON）
    metrics = Column(JSON, nullable=False, default=dict)
    # 每个 query 每个策略的原始排名结果（可选，用于深度分析）
    raw_results = Column(JSON, nullable=True)
    status = Column(String(50), default="completed")  # completed / failed
    error_message = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    dataset = relationship("RAGEvalDataset", back_populates="runs")
    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        Index("idx_rag_eval_runs_dataset_id", "dataset_id"),
        Index("idx_rag_eval_runs_created_by", "created_by"),
        Index("idx_rag_eval_runs_created_at", "created_at"),
    )


class TestCaseOutline(Base):
    __tablename__ = "test_case_outlines"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    file_name = Column(String(255), nullable=True)
    file_path = Column(String(500), nullable=True)
    result_file_path = Column(String(500), nullable=True)
    content = Column(Text, nullable=True)
    supplement = Column(Text, nullable=True)
    status = Column(String(50), default="pending")  # pending/generating/completed/failed
    total_scenes = Column(Integer, default=0)
    generated_count = Column(Integer, default=0)
    # 已处理场景数（与 total_scenes 同口径，用于进度展示）
    processed_scenes = Column(Integer, default=0)
    # 下载次数（用于看板「测试用例下载率」指标）
    download_count = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    # 关联的知识库分类 ID 列表（JSON 数组）
    category_ids = Column(JSON, nullable=True)
    # 是否启用 RAG 增强
    use_rag = Column(Boolean, default=False)
    # 生成时使用的规则模板
    rule_template_id = Column(Integer, ForeignKey("test_case_rule_templates.id"), nullable=True)
    # 生成时使用的测试技能 ID 列表（JSON 数组）
    skill_ids = Column(JSON, nullable=True)
    # 持久化解析后的大纲测试点列表
    scenes = Column(JSON, nullable=True)
    # 实验追踪字段，用于区分不同检索策略 / Agent 配置的生成条件
    experiment_id = Column(String(100), nullable=True, index=True)
    generation_version = Column(String(50), nullable=True)
    # 审批状态：pending_review / approved / rejected
    approval_status = Column(String(50), default="pending_review")
    reviewed_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    creator = relationship("User", foreign_keys=[created_by])
    reviewer = relationship("User", foreign_keys=[reviewed_by])
    rule_template = relationship("TestCaseRuleTemplate", foreign_keys=[rule_template_id])
    test_cases = relationship("TestCase", back_populates="outline", cascade="all, delete-orphan")
    generation_runs = relationship(
        "TestCaseGenerationRun",
        back_populates="outline",
        cascade="all, delete-orphan",
    )


class TestCaseGenerationRun(Base):
    """记录一次 Agentic 测试用例生成运行的状态与轨迹。"""

    __tablename__ = "test_case_generation_runs"

    id = Column(Integer, primary_key=True, index=True)
    outline_id = Column(
        Integer,
        ForeignKey("test_case_outlines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status = Column(String(50), default="pending")
    current_agent = Column(String(50), nullable=True)
    total_scenes = Column(Integer, default=0)
    processed_scenes = Column(Integer, default=0)
    review_round = Column(Integer, default=0)
    generated_count = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    agent_logs = Column(JSON, default=list)
    plan_summary = Column(JSON, nullable=True)
    review_summary = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    outline = relationship("TestCaseOutline", back_populates="generation_runs")

    __table_args__ = (
        Index("idx_generation_runs_outline_id", "outline_id"),
        Index("idx_generation_runs_status", "status"),
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    username = Column(String(100), nullable=True)
    action = Column(String(50), nullable=False, index=True)  # create / update / delete
    resource_type = Column(String(50), nullable=False, index=True)  # rule_template / document / testcase / user / role
    resource_id = Column(Integer, nullable=True)
    resource_name = Column(String(255), nullable=True)
    detail = Column(JSON, nullable=True)
    ip_address = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    user = relationship("User", foreign_keys=[user_id])

    __table_args__ = (
        Index("idx_audit_logs_user_id", "user_id"),
        Index("idx_audit_logs_action", "action"),
        Index("idx_audit_logs_resource_type", "resource_type"),
        Index("idx_audit_logs_created_at", "created_at"),
    )


class TestCase(Base):
    __tablename__ = "test_cases"

    id = Column(Integer, primary_key=True, index=True)
    outline_id = Column(Integer, ForeignKey("test_case_outlines.id"), nullable=True)
    requirement = Column(String(500), nullable=True)
    module = Column(String(255), nullable=True)
    title = Column(String(255), nullable=False)
    case_type = Column(String(50), default="测试用例")
    priority = Column(String(20), default="中")
    precondition = Column(Text, nullable=True)
    owner = Column(String(100), nullable=True)
    steps = Column(JSON, default=list)
    expected_result = Column(Text, nullable=True)
    test_data = Column(Text, nullable=True)
    status = Column(String(50), default="草稿")
    # 对应 outline.scenes 数组的下标
    scene_index = Column(Integer, nullable=True)
    # 匹配状态：matched / unmatched
    match_status = Column(String(50), default="unmatched")
    # 匹配方式：ai / manual
    matched_by = Column(String(50), default="ai")
    # 审批状态：pending / approved / rejected
    approval_status = Column(String(50), default="pending")
    # 实验追踪字段，与 outline 保持一致
    experiment_id = Column(String(100), nullable=True, index=True)
    generation_version = Column(String(50), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    outline = relationship("TestCaseOutline", back_populates="test_cases")
    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        Index("idx_test_cases_outline_scene", "outline_id", "scene_index"),
        Index("idx_test_cases_approval", "approval_status"),
        Index("idx_test_cases_match", "match_status"),
    )


class AutoTestReport(Base):
    __tablename__ = "auto_test_reports"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    # openapi.json / uploaded_doc / markdown
    source = Column(String(50), nullable=False)
    source_path = Column(String(500), nullable=True)
    status = Column(String(50), default="pending")  # pending/running/completed/failed
    total = Column(Integer, default=0)
    passed = Column(Integer, default=0)
    failed = Column(Integer, default=0)
    skipped = Column(Integer, default=0)
    # 生成的 pytest 脚本目录
    scripts_path = Column(String(500), nullable=True)
    # HTML/Markdown 报告路径
    report_path = Column(String(500), nullable=True)
    report_md_path = Column(String(500), nullable=True)
    # 错误信息
    error_message = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        Index("idx_auto_test_reports_status", "status"),
        Index("idx_auto_test_reports_created_by", "created_by"),
    )


class LLMUsage(Base):
    __tablename__ = "llm_usages"

    id = Column(Integer, primary_key=True, index=True)
    outline_id = Column(Integer, ForeignKey("test_case_outlines.id"), nullable=True, index=True)
    scene_index = Column(Integer, nullable=True)
    request_type = Column(String(50), nullable=False, index=True)  # parse / generate / chat / auto_test
    model = Column(String(100), nullable=False)
    input_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    latency_ms = Column(Integer, default=0)
    cost_usd = Column(Integer, nullable=True)  # 估算成本，单位：百万分之一美元（避免浮点）
    status = Column(String(50), default="success")  # success / error
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    outline = relationship("TestCaseOutline", foreign_keys=[outline_id])

    __table_args__ = (
        Index("idx_llm_usages_outline_id", "outline_id"),
        Index("idx_llm_usages_request_type", "request_type"),
        Index("idx_llm_usages_created_at", "created_at"),
    )
