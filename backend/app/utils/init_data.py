from app.core.security import get_password_hash
from app.core.config import settings
from app.core.logging import LOGGER as logger
from app.db.models import User, Role, Permission, RolePermission, Menu, Category, TestCaseRuleTemplate, TestCaseSkill
from app.core.constants import DefaultRole, PermissionAction
from pathlib import Path

from app.services.rule_template_service import validate_rule_template_content
from app.services.testcase_execution_config import execution_config_from_content


def _init_system_rule_template(db):
    """从默认规则文件初始化或更新系统级规则模板记录。"""
    rules_path = settings.TEST_CASE_RULES_PATH
    try:
        with open(rules_path, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        logger.warning(f"[INIT] Failed to load system rule template from {rules_path}: {e}")
        return

    is_valid, error_msg = validate_rule_template_content(content)
    if not is_valid:
        logger.warning(f"[INIT] System rule template validation failed: {error_msg}")
        return
    try:
        execution_config, _ = execution_config_from_content(content, "rule")
    except ValueError as exc:
        logger.warning(f"[INIT] System rule execution config validation failed: {exc}")
        return

    existing = db.query(TestCaseRuleTemplate).filter(TestCaseRuleTemplate.is_builtin == True).first()

    if existing:
        existing.name = "系统默认规则"
        existing.description = "系统内置默认规则模板"
        existing.content = content
        existing.execution_config = execution_config
        existing.config_version = execution_config["version"]
        existing.file_size = len(content.encode("utf-8"))
        existing.is_active = True
        existing.purpose = "both"
        existing.visibility = "system"
    else:
        template = TestCaseRuleTemplate(
            name="系统默认规则",
            description="系统内置默认规则模板",
            file_name="ai_test_case_rules.md",
            file_path=rules_path,
            file_size=len(content.encode("utf-8")),
            content=content,
            execution_config=execution_config,
            config_version=execution_config["version"],
            visibility="system",
            purpose="both",
            is_builtin=True,
            created_by=None,
            is_active=True,
        )
        db.add(template)

    db.commit()
    logger.info(f"[INIT] System rule template initialized/updated from {rules_path}")


def _init_system_skills(db):
    """初始化系统内置测试技能。"""
    system_skills = [
        {
            "name": "通用测试技能",
            "purpose": "both",
            "category": "general",
            "description": "强化 Happy Path、Negative Path、Edge Cases 的识别与覆盖",
            "content": """## 通用测试技能

当场景描述较为笼统或你不确定属于哪类专项测试时，使用本技能补充以下覆盖维度：

1. Happy Path：用户按正确流程完成操作，验证核心闭环和关键数据落库。
2. Negative Path：错误输入、权限异常、业务冲突、重复提交、网络中断等。
3. Edge Cases：空值、极长/极短、0、负数、极大数量、并发、资源占满。
4. 状态流转：若涉及状态变更，必须覆盖核心正常流转和 1 条非法跳转。

注意：不要为了覆盖而覆盖，始终遵循最小充分覆盖原则。
""",
        },
        {
            "name": "接口测试技能",
            "purpose": "both",
            "category": "api",
            "description": "针对 REST/GraphQL/RPC 接口生成更完整的接口测试用例",
            "content": """## 接口测试技能

当场景涉及 API 接口时，在通用覆盖基础上额外关注：

1. HTTP 方法：GET/POST/PUT/DELETE/PATCH 是否正确，方法不支持时是否返回 405。
2. 状态码：明确覆盖 200/201/400/401/403/404/422/500 等关键状态码。
3. 鉴权：未携带 Token、Token 过期、Token 错误、无权限角色访问。
4. 参数校验：缺少必填参数、参数类型错误、参数越界、特殊字符注入、超长字符串。
5. 幂等性：若接口涉及写入，验证重复调用是否幂等（如订单创建、扣款）。
6. 响应结构：验证 code/message/data 结构与文档一致，关键字段存在且类型正确。
7. 超时与重试：模拟后端超时、部分失败、网络异常后的行为。
""",
        },
        {
            "name": "UI 测试技能",
            "purpose": "testcase",
            "category": "ui",
            "description": "针对 Web 前端页面生成更完整的 UI 交互测试用例",
            "content": """## UI 测试技能

当场景涉及前端页面或组件时，在通用覆盖基础上额外关注：

1. 元素可见性：页面加载后核心元素是否正确渲染，空态、加载态、错误态是否完整。
2. 表单校验：必填项、格式错误、长度超限、提交前实时校验、提交后服务端校验提示。
3. 交互反馈：按钮点击后的加载状态、成功/失败提示、弹窗/抽屉开关、分页/筛选。
4. 错误处理：网络失败、接口 500、超时、无权限时的页面表现。
5. 响应式：不同视口下布局是否错乱，关键操作是否仍可完成。
6. 浏览器行为：前进/后退、刷新、表单未保存离开提示。
""",
        },
        {
            "name": "权限安全测试技能",
            "purpose": "both",
            "category": "security",
            "description": "针对权限控制和安全性生成更完整的测试用例",
            "content": """## 权限安全测试技能

当场景涉及用户角色、数据隔离或敏感操作时，在通用覆盖基础上额外关注：

1. 未登录访问：直接访问需要登录的页面或接口，验证是否被拦截并重定向。
2. 越权访问：普通用户访问管理员资源；用户 A 操作用户 B 的数据。
3. 角色切换：同一账号切换角色后，权限是否实时生效，历史会话是否安全。
4. 敏感操作：删除、导出、修改配置等操作是否需要二次确认或额外授权。
5. 数据隔离：列表/详情中是否只能看到自己有权限的数据。
6. 输入安全：XSS、SQL 注入、路径遍历、命令注入等恶意输入是否被过滤。
""",
        },
    ]

    skill_template_root = Path(settings.PROJECT_ROOT) / ".ai" / "skills" / "test-case"
    template_names = {
        "general": "general.md",
        "api": "api.md",
        "ui": "ui.md",
        "security": "security.md",
    }
    file_backed_skills = []
    for skill_data in system_skills:
        template_path = skill_template_root / template_names[skill_data["category"]]
        try:
            content = template_path.read_text(encoding="utf-8")
            execution_config, _ = execution_config_from_content(content, "skill")
        except (OSError, ValueError) as exc:
            logger.warning(f"[INIT] Failed to load system skill template {template_path}: {exc}")
            continue
        file_backed_skills.append({
            **skill_data,
            "content": content,
            "execution_config": execution_config,
            "config_version": execution_config["version"],
        })

    for skill_data in file_backed_skills:
        existing = db.query(TestCaseSkill).filter(
            TestCaseSkill.name == skill_data["name"],
            TestCaseSkill.is_builtin == True,
        ).first()
        if existing:
            existing.description = skill_data["description"]
            existing.content = skill_data["content"]
            existing.execution_config = skill_data["execution_config"]
            existing.config_version = skill_data["config_version"]
            existing.category = skill_data["category"]
            existing.is_active = True
            existing.visibility = "system"
            existing.purpose = skill_data["purpose"]
        else:
            skill = TestCaseSkill(
                name=skill_data["name"],
                description=skill_data["description"],
                category=skill_data["category"],
                content=skill_data["content"],
                execution_config=skill_data["execution_config"],
                config_version=skill_data["config_version"],
                is_active=True,
                is_system=True,
                is_builtin=True,
                visibility="system",
                purpose=skill_data["purpose"],
                created_by=None,
            )
            db.add(skill)
    db.commit()
    logger.info(f"[INIT] {len(file_backed_skills)} system test case skill(s) initialized/updated")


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
                {
                    "name": "RAG 评估",
                    "path": "/knowledge/eval",
                    "component": "RAGEval",
                    "icon": "BarChartOutlined",
                    "sort_order": 4,
                    "permissions": [
                        ("knowledge:eval", "RAG 评估", PermissionAction.CREATE),
                    ],
                },
                {
                    "name": "Wiki",
                    "path": "/knowledge/wiki",
                    "component": "Wiki",
                    "icon": "ReadOutlined",
                    "sort_order": 5,
                    "permissions": [
                        ("document:view", "查看 Wiki", PermissionAction.VIEW),
                        ("wiki:feedback:create", "创建 Wiki 评价", PermissionAction.CREATE),
                        ("wiki:feedback:manage", "管理 Wiki 评价", PermissionAction.UPDATE),
                        ("wiki:note:create", "创建 Wiki 笔记", PermissionAction.CREATE),
                        ("wiki:note:manage", "管理 Wiki 笔记", PermissionAction.UPDATE),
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
                {
                    "name": "测试技能管理",
                    "path": "/testcases/skills",
                    "component": "SkillManage",
                    "icon": "ExperimentOutlined",
                    "sort_order": 3,
                    "permissions": [
                        ("testcase:view", "查看测试技能", PermissionAction.VIEW),
                        ("testcase:create", "创建测试技能", PermissionAction.CREATE),
                        ("testcase:update", "更新测试技能", PermissionAction.UPDATE),
                        ("testcase:delete", "删除测试技能", PermissionAction.DELETE),
                        ("skill:manage_system", "管理系统技能", PermissionAction.UPDATE),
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
        {
            "name": "自动化测试",
            "path": "/auto-test",
            "icon": "RobotOutlined",
            "sort_order": 5,
            "children": [
                {
                    "name": "接口自动化",
                    "path": "/auto-test/projects",
                    "component": "AutoTestManage",
                    "icon": "ApiOutlined",
                    "sort_order": 1,
                    "permissions": [
                        ("auto_test:view", "查看脚本项目", PermissionAction.VIEW),
                        ("auto_test:create", "创建脚本项目", PermissionAction.CREATE),
                        ("auto_test:generate", "生成接口测试脚本", PermissionAction.CREATE),
                        ("auto_test:execute", "执行接口测试脚本", PermissionAction.CREATE),
                        ("automation_memory:publish", "发布团队自动化经验", PermissionAction.UPDATE),
                        ("auto_test:export", "导出接口测试脚本", PermissionAction.EXPORT),
                        ("auto_test:delete", "删除脚本项目", PermissionAction.DELETE),
                    ],
                },
                {
                    "name": "UI 自动化",
                    "path": "/auto-test/ui",
                    "component": "UITestManage",
                    "icon": "DesktopOutlined",
                    "sort_order": 2,
                    "permissions": [
                        ("ui_test:view", "查看 UI 测试", PermissionAction.VIEW),
                        ("ui_test:create", "创建 UI 测试场景", PermissionAction.CREATE),
                        ("ui_test:generate", "生成 UI 测试脚本", PermissionAction.CREATE),
                        ("ui_test:approve", "审批 UI 测试版本", PermissionAction.UPDATE),
                        ("ui_test:execute", "执行 UI 测试任务", PermissionAction.CREATE),
                        ("ui_test:script_view", "查看 Playwright 脚本", PermissionAction.VIEW),
                        ("ui_test:script_import", "导入 Playwright 脚本", PermissionAction.CREATE),
                        ("ui_test:script_build", "构建 Playwright 脚本", PermissionAction.CREATE),
                        ("ui_test:script_approve", "审批 Playwright 脚本", PermissionAction.UPDATE),
                        ("ui_test:script_execute", "运行 Playwright 脚本", PermissionAction.CREATE),
                        ("ui_test:environment_manage", "管理测试环境", PermissionAction.UPDATE),
                    ],
                },
                {
                    "name": "压力测试（规划中）",
                    "path": "/auto-test/load",
                    "component": "LoadTestPlanning",
                    "icon": "ThunderboltOutlined",
                    "sort_order": 3,
                    "permissions": [
                        ("auto_test:view", "查看压力测试规划", PermissionAction.VIEW),
                    ],
                },
                {
                    "name": "执行记录",
                    "path": "/auto-test/executions",
                    "component": "AutomationExecutionRecords",
                    "icon": "ClockCircleOutlined",
                    "sort_order": 4,
                    "permissions": [
                        ("auto_test:view", "查看自动化执行记录", PermissionAction.VIEW),
                        ("ui_test:view", "查看 UI 执行记录", PermissionAction.VIEW),
                    ],
                },
                {
                    "name": "环境配置",
                    "path": "/auto-test/environments",
                    "component": "AutomationEnvironmentManage",
                    "icon": "SettingOutlined",
                    "sort_order": 5,
                    "permissions": [
                        ("ui_test:environment_manage", "管理自动化测试环境", PermissionAction.UPDATE),
                    ],
                },
            ],
        },
    ]

    def create_menu_and_perms(parent_id, menu_list):
        for m in menu_list:
            # Check existing
            existing = db.query(Menu).filter(Menu.path == m.get("path")).first() if m.get("path") else None
            if existing:
                menu = existing
                menu.name = m["name"]
                menu.component = m.get("component")
                menu.icon = m.get("icon")
                menu.parent_id = parent_id
                menu.sort_order = m.get("sort_order", 0)
                menu.is_visible = True
                db.commit()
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

    obsolete_menu = db.query(Menu).filter(Menu.path == "/auto-test/reports").first()
    if obsolete_menu:
        db.delete(obsolete_menu)
        db.commit()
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

    # 2.8 Initialize system default test case skills
    _init_system_skills(db)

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
        user_codes = {
            "dashboard:view", "document:view", "knowledge:view", "knowledge:chat",
            "wiki:feedback:create", "wiki:note:create",
        }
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
        initial_password = settings.INITIAL_ADMIN_PASSWORD or "admin123"
        admin_user = User(
            username="admin",
            email="admin@example.com",
            full_name="超级管理员",
            hashed_password=get_password_hash(initial_password),
            role_id=super_admin.id if super_admin else None,
            is_active=True,
            is_superuser=True,
        )
        db.add(admin_user)
        db.commit()
