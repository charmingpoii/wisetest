from app.core.security import get_password_hash
from app.core.config import settings
from app.db.models import User, Role, Permission, RolePermission, Menu, Category, TestCaseRuleTemplate
from app.core.constants import DefaultRole, PermissionAction
from app.services.rule_template_service import validate_rule_template_content


def _init_system_rule_template(db):
    """从默认规则文件初始化或更新系统级规则模板记录。"""
    rules_path = settings.TEST_CASE_RULES_PATH
    try:
        with open(rules_path, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        print(f"[INIT] Failed to load system rule template from {rules_path}: {e}")
        return

    is_valid, error_msg = validate_rule_template_content(content)
    if not is_valid:
        print(f"[INIT] System rule template validation failed: {error_msg}")
        return

    existing = db.query(TestCaseRuleTemplate).filter(
        TestCaseRuleTemplate.visibility == "system"
    ).first()

    if existing:
        existing.name = "系统默认规则"
        existing.description = "系统内置默认规则模板"
        existing.content = content
        existing.file_size = len(content.encode("utf-8"))
        existing.is_active = True
    else:
        template = TestCaseRuleTemplate(
            name="系统默认规则",
            description="系统内置默认规则模板",
            file_name="ai_test_case_rules.md",
            file_path=rules_path,
            file_size=len(content.encode("utf-8")),
            content=content,
            visibility="system",
            created_by=None,
            is_active=True,
        )
        db.add(template)

    db.commit()
    print(f"[INIT] System rule template initialized/updated from {rules_path}")


def seed_data(db):
    """Seed default roles, menus, permissions and super admin user."""

    # 1. Create default roles
    roles_data = [
        {"name": DefaultRole.SUPER_ADMIN, "description": "超级管理员，拥有所有权限", "is_system": True},
        {"name": DefaultRole.ADMIN, "description": "系统管理员", "is_system": True},
        {"name": DefaultRole.USER, "description": "普通用户", "is_system": True},
    ]
    role_map = {}
    for r in roles_data:
        existing = db.query(Role).filter(Role.name == r["name"]).first()
        if not existing:
            role = Role(name=r["name"], description=r["description"], is_system=r["is_system"])
            db.add(role)
            db.commit()
            db.refresh(role)
            role_map[r["name"]] = role
        else:
            role_map[r["name"]] = existing

    # 2. Create menus and permissions
    menus_data = [
        {
            "name": "系统看板",
            "path": "/dashboard",
            "component": "Dashboard",
            "icon": "DashboardOutlined",
            "sort_order": 1,
            "permissions": [("dashboard:view", "查看看板", PermissionAction.VIEW)],
        },
        {
            "name": "测试平台管理",
            "path": "/knowledge",
            "icon": "BookOutlined",
            "sort_order": 2,
            "children": [
                {
                    "name": "文档管理",
                    "path": "/knowledge/documents",
                    "component": "DocumentManage",
                    "icon": "FileTextOutlined",
                    "sort_order": 1,
                    "permissions": [
                        ("document:view", "查看文档", PermissionAction.VIEW),
                        ("document:create", "上传文档", PermissionAction.CREATE),
                        ("document:update", "更新文档", PermissionAction.UPDATE),
                        ("document:delete", "删除文档", PermissionAction.DELETE),
                    ],
                },
                {
                    "name": "智能检索",
                    "path": "/knowledge/search",
                    "component": "KnowledgeSearch",
                    "icon": "SearchOutlined",
                    "sort_order": 2,
                    "permissions": [
                        ("knowledge:view", "查看检索", PermissionAction.VIEW),
                    ],
                },
                {
                    "name": "智能对话",
                    "path": "/knowledge/chat",
                    "component": "RAGChat",
                    "icon": "MessageOutlined",
                    "sort_order": 3,
                    "permissions": [
                        ("knowledge:chat", "智能对话", PermissionAction.CREATE),
                    ],
                },
            ],
        },
        {
            "name": "慧测中心",
            "path": "/testcases",
            "icon": "ExperimentOutlined",
            "sort_order": 3,
            "children": [
                {
                    "name": "测试用例生成",
                    "path": "/testcases/list",
                    "component": "TestCaseManage",
                    "icon": "FileProtectOutlined",
                    "sort_order": 1,
                    "permissions": [
                        ("testcase:view", "查看测试用例", PermissionAction.VIEW),
                        ("testcase:create", "生成测试用例", PermissionAction.CREATE),
                        ("testcase:update", "更新测试用例", PermissionAction.UPDATE),
                        ("testcase:delete", "删除测试用例", PermissionAction.DELETE),
                        ("testcase:export", "导出测试用例", PermissionAction.EXPORT),
                    ],
                },
                {
                    "name": "规则模板管理",
                    "path": "/testcases/rule-templates",
                    "component": "RuleTemplateManage",
                    "icon": "FileTextOutlined",
                    "sort_order": 2,
                    "permissions": [
                        ("testcase:view", "查看规则模板", PermissionAction.VIEW),
                        ("testcase:create", "创建规则模板", PermissionAction.CREATE),
                        ("testcase:update", "更新规则模板", PermissionAction.UPDATE),
                        ("testcase:delete", "删除规则模板", PermissionAction.DELETE),
                        ("rule_template:manage_system", "管理系统模板", PermissionAction.UPDATE),
                    ],
                },
            ],
        },
        {
            "name": "系统管理",
            "path": "/system",
            "icon": "SettingOutlined",
            "sort_order": 4,
            "children": [
                {
                    "name": "用户管理",
                    "path": "/system/users",
                    "component": "UserManage",
                    "icon": "UserOutlined",
                    "sort_order": 1,
                    "permissions": [
                        ("user:view", "查看用户", PermissionAction.VIEW),
                        ("user:create", "创建用户", PermissionAction.CREATE),
                        ("user:update", "更新用户", PermissionAction.UPDATE),
                        ("user:delete", "删除用户", PermissionAction.DELETE),
                    ],
                },
                {
                    "name": "角色权限",
                    "path": "/system/roles",
                    "component": "RoleManage",
                    "icon": "SafetyOutlined",
                    "sort_order": 2,
                    "permissions": [
                        ("role:view", "查看角色", PermissionAction.VIEW),
                        ("role:create", "创建角色", PermissionAction.CREATE),
                        ("role:update", "更新角色", PermissionAction.UPDATE),
                        ("role:delete", "删除角色", PermissionAction.DELETE),
                    ],
                },
                {
                    "name": "审计日志",
                    "path": "/system/audit-logs",
                    "component": "AuditLogManage",
                    "icon": "AuditOutlined",
                    "sort_order": 3,
                    "permissions": [
                        ("audit:view", "查看审计日志", PermissionAction.VIEW),
                    ],
                },
            ],
        },
    ]

    def create_menu_and_perms(parent_id, menu_list):
        for m in menu_list:
            # Check existing
            existing = db.query(Menu).filter(Menu.path == m.get("path"), Menu.name == m["name"]).first()
            if existing:
                menu = existing
            else:
                menu = Menu(
                    name=m["name"],
                    path=m.get("path"),
                    component=m.get("component"),
                    icon=m.get("icon"),
                    parent_id=parent_id,
                    sort_order=m.get("sort_order", 0),
                    is_visible=True,
                )
                db.add(menu)
                db.commit()
                db.refresh(menu)

            # Create permissions for this menu
            for perm_code, perm_name, action in m.get("permissions", []):
                existing_perm = db.query(Permission).filter(Permission.code == perm_code).first()
                if not existing_perm:
                    perm = Permission(
                        code=perm_code,
                        name=perm_name,
                        description=f"{perm_name} - {m['name']}",
                        menu_id=menu.id,
                        action=action,
                    )
                    db.add(perm)
                    db.commit()
                    db.refresh(perm)

            # Children
            if "children" in m:
                create_menu_and_perms(menu.id, m["children"])

    create_menu_and_perms(None, menus_data)

    # 2.5 Remove old submenu that was moved to top-level
    old_menu = db.query(Menu).filter(Menu.path == "/knowledge/testcases", Menu.name == "测试用例生成").first()
    if old_menu:
        db.delete(old_menu)
        db.commit()

    # 2.6 Remove old standalone "测试用例生成" top-level menu (now under 慧测中心)
    old_standalone = db.query(Menu).filter(Menu.path == "/testcases", Menu.name == "测试用例生成").first()
    if old_standalone:
        db.delete(old_standalone)
        db.commit()

    # 2.7 Initialize system default rule template from file
    _init_system_rule_template(db)

    # 3. Assign permissions to roles
    all_perms = db.query(Permission).all()
    perm_ids = [p.id for p in all_perms]

    # Super admin gets all
    super_admin = role_map.get(DefaultRole.SUPER_ADMIN)
    if super_admin:
        existing_perm_ids = {rp.permission_id for rp in db.query(RolePermission).filter(RolePermission.role_id == super_admin.id).all()}
        new_ids = [pid for pid in perm_ids if pid not in existing_perm_ids]
        for pid in new_ids:
            db.add(RolePermission(role_id=super_admin.id, permission_id=pid))
        db.commit()

    # Admin gets most except super-admin only perms
    admin = role_map.get(DefaultRole.ADMIN)
    if admin:
        exclude_codes = {"role:delete"}  # Admin can't delete roles
        admin_perm_ids = [p.id for p in all_perms if p.code not in exclude_codes]
        existing = {rp.permission_id for rp in db.query(RolePermission).filter(RolePermission.role_id == admin.id).all()}
        for pid in admin_perm_ids:
            if pid not in existing:
                db.add(RolePermission(role_id=admin.id, permission_id=pid))
        db.commit()

    # User gets view + chat only
    user_role = role_map.get(DefaultRole.USER)
    if user_role:
        user_codes = {"dashboard:view", "document:view", "knowledge:view", "knowledge:chat"}
        user_perm_ids = [p.id for p in all_perms if p.code in user_codes]
        existing = {rp.permission_id for rp in db.query(RolePermission).filter(RolePermission.role_id == user_role.id).all()}
        for pid in user_perm_ids:
            if pid not in existing:
                db.add(RolePermission(role_id=user_role.id, permission_id=pid))
        db.commit()

    # 4. Create default category
    if not db.query(Category).filter(Category.name == "未分类").first():
        default_cat = Category(name="未分类", sort_order=0)
        db.add(default_cat)
        db.commit()

    # 5. Create super admin user
    if not db.query(User).filter(User.username == "admin").first():
        admin_user = User(
            username="admin",
            email="admin@example.com",
            full_name="超级管理员",
            hashed_password=get_password_hash("admin123"),
            role_id=super_admin.id if super_admin else None,
            is_active=True,
            is_superuser=True,
        )
        db.add(admin_user)
        db.commit()
