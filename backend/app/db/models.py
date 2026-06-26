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
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    category = relationship("Category", back_populates="documents")
    uploader = relationship("User")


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
