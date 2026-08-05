from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, ForeignKey, JSON, Index, UniqueConstraint, CheckConstraint, text
from sqlalchemy.orm import relationship

from app.core.time import utc_now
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
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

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
    created_at = Column(DateTime, default=utc_now)

    menu = relationship("Menu", back_populates="permissions")
    roles = relationship("Role", secondary="role_permissions", back_populates="permissions")


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    description = Column(String(255), nullable=True)
    is_system = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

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
    default_rule_template_id = Column(
        Integer,
        ForeignKey(
            "test_case_rule_templates.id",
            name="fk_users_default_rule_template",
            use_alter=True,
        ),
        nullable=True,
    )
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    role = relationship("Role", back_populates="users")
    default_rule_template = relationship("TestCaseRuleTemplate", foreign_keys=[default_rule_template_id])


class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    parent_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    children = relationship("Category", backref="parent", remote_side=[id])
    documents = relationship("Document", back_populates="category")


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    original_name = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_type = Column(String(50), nullable=False)
    mime_type = Column(String(255), nullable=True)
    file_size = Column(Integer, nullable=False)
    page_count = Column(Integer, nullable=True)
    storage_backend = Column(String(30), nullable=False, default="local")
    storage_key = Column(String(1000), nullable=True)
    status = Column(String(50), default="pending")  # pending, processing, completed, failed
    parse_status = Column(String(30), nullable=False, default="pending")
    parse_error = Column(Text, nullable=True)
    index_status = Column(String(30), nullable=False, default="pending")
    index_error = Column(Text, nullable=True)
    preview_status = Column(String(30), nullable=False, default="not_required")
    preview_error = Column(Text, nullable=True)
    preview_storage_backend = Column(String(30), nullable=True)
    preview_storage_key = Column(String(1000), nullable=True)
    preview_mime_type = Column(String(255), nullable=True)
    preview_source_hash = Column(String(64), nullable=True)
    chunk_count = Column(Integer, default=0)
    meta_info = Column(JSON, nullable=True)
    # Wiki 相关字段
    wiki_content = Column(Text, nullable=True)
    wiki_status = Column(String(50), default="pending")  # pending / processing / completed / failed
    wiki_error_message = Column(Text, nullable=True)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    category = relationship("Category", back_populates="documents")
    uploader = relationship("User")
    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")
    notes = relationship("WikiNote", back_populates="document", cascade="all, delete-orphan")

    @property
    def has_file(self) -> bool:
        return bool(self.file_path)

    __table_args__ = (
        Index("idx_documents_category_status", "category_id", "status"),
        Index("idx_documents_wiki_status", "wiki_status"),
        Index("idx_documents_status_created", "status", "created_at"),
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(Integer, primary_key=True, index=True)
    chunk_key = Column(String(255), nullable=False, unique=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    ordinal = Column(Integer, nullable=False)
    page_number = Column(Integer, nullable=True)
    source_start = Column(Integer, nullable=True)
    source_end = Column(Integer, nullable=True)
    content = Column(Text, nullable=False)
    content_hash = Column(String(64), nullable=False, index=True)
    hit_count = Column(Integer, nullable=False, default=0)
    meta_info = Column(JSON, nullable=True, default=dict)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    document = relationship("Document", back_populates="chunks")

    __table_args__ = (
        UniqueConstraint("document_id", "ordinal", name="uq_document_chunks_document_ordinal"),
        Index("idx_document_chunks_document_page", "document_id", "page_number"),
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
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    outgoing_links = relationship("WikiLink", foreign_keys="WikiLink.source_id", back_populates="source", cascade="all, delete-orphan")
    incoming_links = relationship("WikiLink", foreign_keys="WikiLink.target_id", back_populates="target")
    notes = relationship("WikiNote", back_populates="page", cascade="all, delete-orphan")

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
    created_at = Column(DateTime, default=utc_now)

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
    created_at = Column(DateTime, default=utc_now)

    user = relationship("User")

    __table_args__ = (
        Index("idx_chat_user_session", "user_id", "session_id"),
    )


class ContentEvaluation(Base):
    __tablename__ = "content_evaluations"

    id = Column(Integer, primary_key=True, index=True)
    target_type = Column(String(30), nullable=False)
    target_key = Column(String(255), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    rating = Column(Integer, nullable=True)
    vote = Column(Integer, nullable=True)
    tags = Column(JSON, nullable=True, default=list)
    comment = Column(Text, nullable=True)
    context_snapshot = Column(JSON, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    negative_status = Column(String(30), nullable=False, default="open")
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    user = relationship("User")

    __table_args__ = (
        UniqueConstraint("target_type", "target_key", "user_id", name="uq_content_evaluations_user_target"),
        Index("idx_content_evaluations_target", "target_type", "target_key", "is_active"),
        Index("idx_content_evaluations_negative", "vote", "negative_status", "is_active"),
    )


class WikiNote(Base):
    __tablename__ = "wiki_notes"

    id = Column(Integer, primary_key=True, index=True)
    page_id = Column(Integer, ForeignKey("wiki_pages.id", ondelete="CASCADE"), nullable=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    note_type = Column(String(30), nullable=False, default="page")
    content = Column(Text, nullable=False, default="")
    visibility = Column(String(20), nullable=False, default="private")
    color = Column(String(30), nullable=True)
    tags = Column(JSON, nullable=True, default=list)
    anchor = Column(JSON, nullable=True)
    page_content_hash = Column(String(64), nullable=True)
    document_content_hash = Column(String(64), nullable=True)
    anchor_status = Column(String(30), nullable=False, default="attached")
    index_status = Column(String(30), nullable=False, default="not_indexed")
    index_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    page = relationship("WikiPage", back_populates="notes")
    document = relationship("Document", back_populates="notes")
    user = relationship("User")

    __table_args__ = (
        Index("idx_wiki_notes_page_visibility", "page_id", "visibility"),
        Index("idx_wiki_notes_document_visibility", "document_id", "visibility"),
        Index("idx_wiki_notes_user_page", "user_id", "page_id"),
        Index("idx_wiki_notes_user_document", "user_id", "document_id"),
        Index("idx_wiki_notes_index_status", "index_status"),
        CheckConstraint(
            "(page_id IS NOT NULL AND document_id IS NULL) OR "
            "(page_id IS NULL AND document_id IS NOT NULL)",
            name="ck_wiki_notes_single_target",
        ),
        Index(
            "uq_wiki_notes_page_note",
            "page_id",
            "user_id",
            unique=True,
            postgresql_where=text("note_type = 'page'"),
            sqlite_where=text("note_type = 'page'"),
        ),
        Index(
            "uq_wiki_notes_document_note",
            "document_id",
            "user_id",
            unique=True,
            postgresql_where=text("note_type = 'page' AND document_id IS NOT NULL"),
            sqlite_where=text("note_type = 'page' AND document_id IS NOT NULL"),
        ),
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
    execution_config = Column(JSON, nullable=True)
    config_version = Column(Integer, nullable=False, default=1)
    purpose = Column(String(30), nullable=False, default="testcase")
    visibility = Column(String(20), nullable=False, default="private")
    is_builtin = Column(Boolean, nullable=False, default=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        Index("idx_rule_templates_created_by", "created_by"),
        Index("idx_rule_templates_visibility", "visibility"),
        Index("idx_rule_templates_active_visibility", "is_active", "visibility"),
        Index("idx_rule_templates_active_purpose", "is_active", "purpose"),
    )


class TestCaseSkill(Base):
    __tablename__ = "test_case_skills"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(String(500), nullable=True)
    category = Column(String(50), nullable=False, default="general")
    content = Column(Text, nullable=False)
    execution_config = Column(JSON, nullable=True)
    config_version = Column(Integer, nullable=False, default=1)
    purpose = Column(String(30), nullable=False, default="testcase")
    visibility = Column(String(20), nullable=False, default="private")
    is_active = Column(Boolean, default=True)
    is_system = Column(Boolean, default=False)
    is_builtin = Column(Boolean, nullable=False, default=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        Index("idx_test_case_skills_category", "category"),
        Index("idx_test_case_skills_active", "is_active"),
        Index("idx_test_case_skills_system", "is_system"),
        Index("idx_test_case_skills_visibility", "visibility"),
        Index("idx_test_case_skills_active_visibility", "is_active", "visibility"),
        Index("idx_test_case_skills_created_by", "created_by"),
        Index("idx_test_case_skills_active_purpose", "is_active", "purpose"),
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
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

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
    created_at = Column(DateTime, default=utc_now)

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
    # Bindings are per-generation intent; skill_ids is retained for old clients.
    skill_bindings = Column(JSON, nullable=True)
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
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    creator = relationship("User", foreign_keys=[created_by])
    reviewer = relationship("User", foreign_keys=[reviewed_by])
    rule_template = relationship("TestCaseRuleTemplate", foreign_keys=[rule_template_id])
    test_cases = relationship("TestCase", back_populates="outline", cascade="all, delete-orphan")
    generation_runs = relationship(
        "TestCaseGenerationRun",
        back_populates="outline",
        cascade="all, delete-orphan",
    )

    @property
    def has_source_file(self) -> bool:
        return bool(self.file_path)

    @property
    def has_result_file(self) -> bool:
        return bool(self.result_file_path)

    __table_args__ = (
        Index("idx_outlines_status_created", "status", "created_at"),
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
    effective_config = Column(JSON, nullable=True)
    scene_skill_snapshots = Column(JSON, nullable=True)
    count_diagnostics = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    outline = relationship("TestCaseOutline", back_populates="generation_runs")

    __table_args__ = (
        Index("idx_generation_runs_outline_id", "outline_id"),
        Index("idx_generation_runs_status", "status"),
    )


class BackgroundJob(Base):
    __tablename__ = "background_jobs"

    id = Column(Integer, primary_key=True, index=True)
    task_type = Column(String(100), nullable=False)
    dedupe_key = Column(String(255), nullable=True)
    payload = Column(JSON, nullable=False, default=dict)
    status = Column(String(20), nullable=False, default="pending")
    attempts = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=3)
    available_at = Column(DateTime, nullable=False, default=utc_now)
    lease_until = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    updated_at = Column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        Index("idx_background_jobs_claim", "status", "available_at", "lease_until"),
        Index("idx_background_jobs_type", "task_type"),
        Index("idx_background_jobs_dedupe", "dedupe_key"),
        Index(
            "uq_background_jobs_active_dedupe",
            "dedupe_key",
            unique=True,
            postgresql_where=text("dedupe_key IS NOT NULL AND status IN ('pending', 'running')"),
            sqlite_where=text("dedupe_key IS NOT NULL AND status IN ('pending', 'running')"),
        ),
    )


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"

    worker_id = Column(String(255), primary_key=True)
    started_at = Column(DateTime, nullable=False, default=utc_now)
    last_seen_at = Column(DateTime, nullable=False, default=utc_now, index=True)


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
    created_at = Column(DateTime, default=utc_now, index=True)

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
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    outline = relationship("TestCaseOutline", back_populates="test_cases")
    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        Index("idx_test_cases_outline_scene", "outline_id", "scene_index"),
        Index("idx_test_cases_approval", "approval_status"),
        Index("idx_test_cases_match", "match_status"),
        Index("idx_test_cases_approval_created", "approval_status", "created_at"),
    )


class AutoTestProject(Base):
    __tablename__ = "auto_test_projects"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    document_type = Column(String(30), nullable=False)
    source_name = Column(String(255), nullable=False)
    source_path = Column(String(500), nullable=False)
    source_size = Column(Integer, nullable=False, default=0)
    normalized_spec = Column(JSON, nullable=False, default=dict)
    parse_warnings = Column(JSON, nullable=False, default=list)
    auth_schemes = Column(JSON, nullable=False, default=list)
    operation_count = Column(Integer, nullable=False, default=0)
    latest_version_id = Column(Integer, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    creator = relationship("User", foreign_keys=[created_by])
    versions = relationship(
        "AutoTestGenerationVersion",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="AutoTestGenerationVersion.version_number",
    )

    __table_args__ = (
        Index("idx_auto_test_projects_created_by", "created_by"),
        Index("idx_auto_test_projects_created_at", "created_at"),
    )


class AutoTestGenerationVersion(Base):
    __tablename__ = "auto_test_generation_versions"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey("auto_test_projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number = Column(Integer, nullable=False)
    status = Column(String(50), nullable=False, default="pending")
    selected_operation_keys = Column(JSON, nullable=False, default=list)
    regenerate_operation_keys = Column(JSON, nullable=False, default=list)
    client_type = Column(String(20), nullable=False, default="httpx")
    auth_config = Column(JSON, nullable=False, default=dict)
    rule_template_id = Column(Integer, nullable=True)
    rule_snapshot = Column(JSON, nullable=True)
    skill_ids = Column(JSON, nullable=False, default=list)
    skill_snapshots = Column(JSON, nullable=False, default=list)
    supplement = Column(Text, nullable=True)
    base_version_id = Column(Integer, nullable=True)
    generation_manifest = Column(JSON, nullable=True)
    validation_results = Column(JSON, nullable=True)
    artifact_path = Column(String(500), nullable=True)
    operation_count = Column(Integer, nullable=False, default=0)
    test_count = Column(Integer, nullable=False, default=0)
    warning_count = Column(Integer, nullable=False, default=0)
    error_message = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    project = relationship("AutoTestProject", back_populates="versions")
    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        Index("uq_auto_test_project_version", "project_id", "version_number", unique=True),
        Index("idx_auto_test_versions_status", "status"),
        Index("idx_auto_test_versions_created_at", "created_at"),
    )


class LLMUsage(Base):
    __tablename__ = "llm_usages"

    id = Column(Integer, primary_key=True, index=True)
    outline_id = Column(
        Integer,
        ForeignKey("test_case_outlines.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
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
    created_at = Column(DateTime, default=utc_now, index=True)

    outline = relationship("TestCaseOutline", foreign_keys=[outline_id])

    __table_args__ = (
        Index("idx_llm_usages_outline_id", "outline_id"),
        Index("idx_llm_usages_request_type", "request_type"),
        Index("idx_llm_usages_created_at", "created_at"),
    )
