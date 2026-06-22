# 项目数据结构规范

> 本文档描述智能测试平台的所有数据模型、Schema 定义及类型规范。
> 后端使用 **SQLAlchemy ORM** + **Pydantic v2**，前端使用 **TypeScript Interface**。

---

## 目录

1. [数据库模型（SQLAlchemy）](#一数据库模型sqlalchemy)
2. [API Schema（Pydantic）](#二api-schemapydantic)
3. [前端类型（TypeScript）](#三前端类型typescript)
4. [实体关系图](#四实体关系图)
5. [字段规范说明](#五字段规范说明)

---

## 一、数据库模型（SQLAlchemy）

### 1.1 系统管理模块

#### `menus` — 菜单表

| 字段 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| id | Integer | PK, index | auto | 主键 |
| name | String(100) | NOT NULL | — | 菜单名称 |
| path | String(200) | nullable | — | 路由路径 |
| component | String(200) | nullable | — | 前端组件路径 |
| icon | String(100) | nullable | — | 图标类名 |
| parent_id | Integer | FK → menus.id, nullable | — | 父菜单ID（自关联） |
| sort_order | Integer | — | 0 | 排序序号 |
| is_visible | Boolean | — | True | 是否可见 |
| created_at | DateTime | — | utcnow | 创建时间 |
| updated_at | DateTime | — | utcnow | 更新时间 |

**关系**：
- `children` → Menu（一对多，自关联）
- `permissions` → Permission（一对多，级联删除）

---

#### `permissions` — 权限表

| 字段 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| id | Integer | PK, index | auto | 主键 |
| code | String(100) | UNIQUE, NOT NULL, index | — | 权限编码（如 `testcase:create`） |
| name | String(100) | NOT NULL | — | 权限名称 |
| description | String(255) | nullable | — | 描述 |
| menu_id | Integer | FK → menus.id, nullable | — | 关联菜单 |
| action | String(50) | NOT NULL | — | 动作：view / create / update / delete / export |
| created_at | DateTime | — | utcnow | 创建时间 |

**关系**：
- `menu` → Menu（多对一）
- `roles` → Role（多对多，通过 role_permissions 关联）

---

#### `role_permissions` — 角色权限关联表

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| role_id | Integer | PK, FK → roles.id, CASCADE | 角色ID |
| permission_id | Integer | PK, FK → permissions.id, CASCADE | 权限ID |

---

#### `roles` — 角色表

| 字段 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| id | Integer | PK, index | auto | 主键 |
| name | String(100) | UNIQUE, NOT NULL | — | 角色名称 |
| description | String(255) | nullable | — | 描述 |
| is_system | Boolean | — | False | 是否系统内置角色 |
| created_at | DateTime | — | utcnow | 创建时间 |
| updated_at | DateTime | — | utcnow | 更新时间 |

**关系**：
- `permissions` → Permission（多对多）
- `users` → User（一对多）

---

#### `users` — 用户表

| 字段 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| id | Integer | PK, index | auto | 主键 |
| username | String(100) | UNIQUE, NOT NULL, index | — | 用户名 |
| email | String(255) | UNIQUE, nullable | — | 邮箱 |
| hashed_password | String(255) | NOT NULL | — | 加密密码（bcrypt） |
| full_name | String(100) | nullable | — | 全名 |
| role_id | Integer | FK → roles.id, nullable | — | 角色ID |
| is_active | Boolean | — | True | 是否激活 |
| is_superuser | Boolean | — | False | 是否超级用户 |
| last_login | DateTime | nullable | — | 最后登录时间 |
| created_at | DateTime | — | utcnow | 创建时间 |
| updated_at | DateTime | — | utcnow | 更新时间 |

**关系**：
- `role` → Role（多对一）

---

### 1.2 知识库模块

#### `categories` — 文档分类表

| 字段 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| id | Integer | PK, index | auto | 主键 |
| name | String(100) | NOT NULL | — | 分类名称 |
| parent_id | Integer | FK → categories.id, nullable | — | 父分类ID（自关联，支持树形） |
| sort_order | Integer | — | 0 | 排序序号 |
| created_at | DateTime | — | utcnow | 创建时间 |
| updated_at | DateTime | — | utcnow | 更新时间 |

**关系**：
- `children` → Category（一对多，自关联）
- `documents` → Document（一对多）

---

#### `documents` — 文档表

| 字段 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| id | Integer | PK, index | auto | 主键 |
| filename | String(255) | NOT NULL | — | 存储文件名（UUID重命名） |
| original_name | String(255) | NOT NULL | — | 原始文件名 |
| file_path | String(500) | NOT NULL | — | 文件存储路径 |
| file_type | String(50) | NOT NULL | — | 文件类型：.pdf/.docx/.md/.txt/.xlsx/.xmind |
| file_size | Integer | NOT NULL | — | 文件大小（字节） |
| status | String(50) | — | "pending" | 状态：pending / processing / completed / failed |
| chunk_count | Integer | — | 0 | 切分块数 |
| meta_info | JSON | nullable | — | 元信息（扩展字段） |
| category_id | Integer | FK → categories.id, nullable | — | 所属分类 |
| uploaded_by | Integer | FK → users.id, nullable | — | 上传者 |
| error_message | Text | nullable | — | 错误信息 |
| created_at | DateTime | — | utcnow | 创建时间 |
| updated_at | DateTime | — | utcnow | 更新时间 |

**关系**：
- `category` → Category（多对一）
- `uploader` → User（多对一）

---

#### `chat_histories` — 对话历史表

| 字段 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| id | Integer | PK, index | auto | 主键 |
| user_id | Integer | FK → users.id, NOT NULL | — | 用户ID |
| session_id | String(100) | NOT NULL, index | — | 会话ID |
| question | Text | NOT NULL | — | 用户问题 |
| answer | Text | NOT NULL | — | AI回答 |
| sources | JSON | nullable | — | 引用来源列表 |
| model | String(100) | nullable | — | 使用的模型 |
| created_at | DateTime | — | utcnow | 创建时间 |

**索引**：
- `idx_chat_user_session` (user_id, session_id)

**关系**：
- `user` → User（多对一）

---

### 1.3 测试用例模块

#### `test_case_outlines` — 测试大纲表

| 字段 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| id | Integer | PK, index | auto | 主键 |
| title | String(255) | NOT NULL | — | 大纲标题 |
| file_name | String(255) | nullable | — | 原始文件名 |
| file_path | String(500) | nullable | — | 文件保存路径 |
| result_file_path | String(500) | nullable | — | 生成的Excel路径 |
| content | Text | nullable | — | 文件解析内容 |
| supplement | Text | nullable | — | 用户补充文字 |
| status | String(50) | — | "pending" | 状态：pending / generating / completed / failed |
| total_scenes | Integer | — | 0 | 总场景数 |
| generated_count | Integer | — | 0 | 已生成数量 |
| error_message | Text | nullable | — | 错误信息 |
| category_ids | JSON | nullable | — | 关联知识库分类ID列表 |
| use_rag | Boolean | — | False | 是否启用RAG增强 |
| created_by | Integer | FK → users.id, nullable | — | 创建者 |
| created_at | DateTime | — | utcnow | 创建时间 |
| updated_at | DateTime | — | utcnow | 更新时间 |

**关系**：
- `creator` → User（多对一）
- `test_cases` → TestCase（一对多，级联删除）

---

#### `test_cases` — 测试用例表

| 字段 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| id | Integer | PK, index | auto | 主键 |
| outline_id | Integer | FK → test_case_outlines.id, nullable | — | 所属大纲 |
| requirement | String(500) | nullable | — | 需求描述 |
| module | String(255) | nullable | — | 所属模块 |
| title | String(255) | NOT NULL | — | 用例标题 |
| case_type | String(50) | — | "测试用例" | 用例类型 |
| priority | String(20) | — | "中" | 优先级：高 / 中 / 低 |
| precondition | Text | nullable | — | 前置条件 |
| owner | String(100) | nullable | — | 建议负责人 |
| steps | JSON | — | `[]` | 步骤列表 `[{step_no, action}]` |
| expected_result | Text | nullable | — | 预期结果 |
| test_data | Text | nullable | — | 测试数据 |
| status | String(50) | — | "草稿" | 状态 |
| created_by | Integer | FK → users.id, nullable | — | 创建者 |
| created_at | DateTime | — | utcnow | 创建时间 |
| updated_at | DateTime | — | utcnow | 更新时间 |

**关系**：
- `outline` → TestCaseOutline（多对一）
- `creator` → User（多对一）

---

## 二、API Schema（Pydantic）

### 2.1 认证模块 (`auth.py`)

```python
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int

class LoginRequest(BaseModel):
    username: str
    password: str

class LoginResponse(BaseModel):
    token: Token
    user: UserOut
```

---

### 2.2 用户模块 (`user.py`)

```python
class UserBase(BaseModel):
    username: str
    email: Optional[EmailStr] = None
    full_name: Optional[str] = None
    is_active: bool = True

class UserCreate(UserBase):
    password: str
    role_id: Optional[int] = None

class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    full_name: Optional[str] = None
    is_active: Optional[bool] = None
    role_id: Optional[int] = None
    password: Optional[str] = None

class UserOut(UserBase):
    id: int
    role_id: Optional[int] = None
    is_superuser: bool = False
    last_login: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    role: Optional[RoleOut] = None

class UserList(BaseModel):
    total: int
    items: List[UserOut]
```

---

### 2.3 角色权限模块 (`role.py` + `menu.py`)

```python
# role.py
class PermissionBase(BaseModel):
    code: str
    name: str
    description: Optional[str] = None
    menu_id: Optional[int] = None
    action: str

class PermissionOut(PermissionBase):
    id: int
    created_at: datetime

class RoleBase(BaseModel):
    name: str
    description: Optional[str] = None

class RoleCreate(RoleBase):
    permission_ids: List[int] = []

class RoleUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    permission_ids: Optional[List[int]] = None

class RoleOut(RoleBase):
    id: int
    is_system: bool
    created_at: datetime
    updated_at: datetime
    permissions: List[PermissionOut] = []

class RoleList(BaseModel):
    total: int
    items: List[RoleOut]

# menu.py
class MenuBase(BaseModel):
    name: str
    path: Optional[str] = None
    component: Optional[str] = None
    icon: Optional[str] = None
    parent_id: Optional[int] = None
    sort_order: int = 0
    is_visible: bool = True

class MenuOut(MenuBase):
    id: int
    created_at: datetime
    updated_at: datetime
    children: Optional[List["MenuOut"]] = None
    permissions: Optional[List["PermissionMini"]] = None

class PermissionMini(BaseModel):
    id: int
    code: str
    name: str
    action: str
```

---

### 2.4 文档分类模块 (`document.py`)

```python
class CategoryBase(BaseModel):
    name: str
    parent_id: Optional[int] = None
    sort_order: int = 0

class CategoryOut(CategoryBase):
    id: int
    created_at: datetime
    updated_at: datetime

class DocumentBase(BaseModel):
    original_name: str
    file_type: str
    file_size: int
    category_id: Optional[int] = None

class DocumentOut(DocumentBase):
    id: int
    filename: str
    file_path: str
    status: str                    # pending / processing / completed / failed
    chunk_count: int
    meta_info: Optional[Dict[str, Any]] = None
    category_name: Optional[str] = None
    uploaded_by: Optional[int] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

class DocumentList(BaseModel):
    total: int
    items: list
```

---

### 2.5 RAG 检索模块 (`rag.py`)

```python
class SearchRequest(BaseModel):
    query: str
    top_k: int = 5
    filter_metadata: Optional[Dict[str, Any]] = None

class SearchResult(BaseModel):
    content: str
    score: float
    document_id: Optional[int] = None
    document_name: Optional[str] = None
    category_name: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

class SearchResponse(BaseModel):
    query: str
    results: List[SearchResult]

class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    stream: bool = False

class ChatResponse(BaseModel):
    answer: str
    sources: List[SearchResult] = []
    session_id: str
    model: Optional[str] = None
```

---

### 2.6 测试用例模块 (`testcase.py`)

```python
# 大纲相关
class TestCaseOutlineBase(BaseModel):
    title: str
    file_name: Optional[str] = None

class TestCaseOutlineOut(TestCaseOutlineBase):
    id: int
    file_path: Optional[str] = None
    result_file_path: Optional[str] = None
    content: Optional[str] = None
    supplement: Optional[str] = None
    status: str = "pending"
    total_scenes: int = 0
    generated_count: int = 0
    error_message: Optional[str] = None
    category_ids: Optional[List[int]] = None
    use_rag: bool = False
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime

class TestCaseOutlineList(BaseModel):
    total: int
    items: List[TestCaseOutlineOut]

# 用例相关
class StepItem(BaseModel):
    step_no: int
    action: str

class TestCaseBase(BaseModel):
    title: str
    requirement: Optional[str] = None
    module: Optional[str] = None
    case_type: str = "测试用例"
    priority: str = "中"
    precondition: Optional[str] = None
    owner: Optional[str] = None
    steps: List[StepItem] = []
    expected_result: Optional[str] = None
    test_data: Optional[str] = None
    status: str = "草稿"

class TestCaseCreate(TestCaseBase):
    outline_id: Optional[int] = None

class TestCaseUpdate(BaseModel):
    title: Optional[str] = None
    requirement: Optional[str] = None
    module: Optional[str] = None
    case_type: Optional[str] = None
    priority: Optional[str] = None
    precondition: Optional[str] = None
    owner: Optional[str] = None
    steps: Optional[List[StepItem]] = None
    expected_result: Optional[str] = None
    test_data: Optional[str] = None
    status: Optional[str] = None

class TestCaseOut(TestCaseBase):
    id: int
    outline_id: Optional[int] = None
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime

class TestCaseList(BaseModel):
    total: int
    items: List[TestCaseOut]

# 生成请求
class GenerateTestCasesRequest(BaseModel):
    outline_id: int

class GenerateTestCasesResponse(BaseModel):
    outline_id: int
    status: str
    message: str
    generated_count: int = 0
```

---

## 三、前端类型（TypeScript）

### 3.1 认证与用户 (`types/auth.ts`)

```typescript
export interface User {
  id: number;
  username: string;
  email: string | null;
  full_name: string | null;
  role_id: number | null;
  is_active: boolean;
  is_superuser: boolean;
  last_login: string | null;
  created_at: string;
  updated_at: string;
  role?: Role | null;
}

export interface Role {
  id: number;
  name: string;
  description: string | null;
  is_system: boolean;
  permissions: Permission[];
}

export interface Permission {
  id: number;
  code: string;
  name: string;
  action: string;
  menu_id: number | null;
}

export interface Token {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface LoginForm {
  username: string;
  password: string;
}

export interface ApiResponse<T = any> {
  code: number;
  message?: string;
  data: T;
}
```

---

## 四、实体关系图

```text
┌─────────────┐       ┌──────────────────┐       ┌─────────────┐
│   users     │◄──────┤  test_case_      │       │   roles     │
│             │       │  outlines        │       │             │
│ - id (PK)   │   1:N │                  │       │ - id (PK)   │
│ - username  │       │ - id (PK)        │       │ - name      │
│ - role_id   ├──────►│ - title          │       │             │
│             │       │ - status         │       │             │
└─────────────┘       │ - category_ids   │       └──────┬──────┘
       ▲              │ - use_rag        │              │
       │              │ - created_by(FK) │              │ M:N
       │              └────────┬─────────┘              │
       │                       │ 1:N                    ▼
       │              ┌────────▼─────────┐       ┌──────────────────┐
       │              │   test_cases     │       │ role_permissions │
       │              │                  │       │                  │
       └──────────────┤ - id (PK)        │       │ - role_id (PK)   │
                      │ - outline_id(FK) │       │ - perm_id (PK)   │
                      │ - title          │       └──────────────────┘
                      │ - steps (JSON)   │              ▲
                      └──────────────────┘              │
                                                         │ M:N
                                              ┌─────────┴──────────┐
                                              │    permissions     │
                                              │    - id (PK)       │
                                              │    - code          │
                                              │    - action        │
                                              │    - menu_id(FK)   │
                                              └─────────┬──────────┘
                                                        │ 1:N
                                              ┌─────────▼──────────┐
                                              │      menus         │
                                              │      - id (PK)     │
                                              │      - parent_id   │
                                              │      (自关联)       │
                                              └────────────────────┘

┌─────────────┐       ┌─────────────┐       ┌─────────────┐
│ categories  │◄──────┤  documents  │       │chat_histories│
│             │  1:N  │             │       │             │
│ - id (PK)   │       │ - id (PK)   │       │ - id (PK)   │
│ - parent_id │       │ - filename  │       │ - user_id   │
│ (自关联)     │       │ - status    │       │ - session_id│
└─────────────┘       │ - category_ │       │ - question  │
                      │   id(FK)    │       │ - answer    │
                      │ - uploaded_ │       │ - sources   │
                      │   by(FK)    │       └─────────────┘
                      └─────────────┘
```

---

## 五、字段规范说明

### 5.1 通用规范

| 规范项 | 说明 |
|--------|------|
| **主键** | 所有表使用自增 `Integer` 作为主键，命名为 `id` |
| **时间戳** | 所有表均包含 `created_at` 和 `updated_at`，使用 `datetime.utcnow` |
| **软删除** | 当前系统未实现软删除，使用物理删除（级联） |
| **外键** | 外键命名格式：`{关联表}_{字段}`，如 `role_id`、`outline_id` |
| **状态枚举** | 使用 `String` 存储状态值，而非数据库 ENUM，便于扩展 |
| **JSON 字段** | 使用 PostgreSQL JSONB 类型（通过 SQLAlchemy JSON），存储结构化数据 |
| **索引** | 外键字段、查询频繁字段、唯一约束字段均需加索引 |

### 5.2 状态枚举值汇总

| 表 | 字段 | 可选值 |
|----|------|--------|
| documents | status | `pending`, `processing`, `completed`, `failed` |
| test_case_outlines | status | `pending`, `generating`, `completed`, `failed` |
| test_cases | status | `草稿` 等（业务自定义） |
| test_cases | priority | `高`, `中`, `低` |
| permissions | action | `view`, `create`, `update`, `delete`, `export` |

### 5.3 前后端类型映射

| 后端类型 | Pydantic | TypeScript | 说明 |
|----------|----------|------------|------|
| `Integer` | `int` | `number` | 主键、外键、计数 |
| `String` | `str` | `string` | 文本、编码、状态 |
| `Text` | `str` | `string` | 长文本、内容 |
| `Boolean` | `bool` | `boolean` | 开关、标记 |
| `DateTime` | `datetime` | `string` | ISO 8601 格式字符串 |
| `JSON` | `Dict / List` | `any / object` | 结构化数据、数组 |
| `Optional[T]` | `Optional[T]` | `T \| null` | 可空字段 |

---

*文档生成时间：2026-06-09*
*版本：v1.0（包含 RAG 知识库关联功能）*
