# 测试用例生成 — 输出结构规范

> 本文档定义测试用例生成模块的全部输出数据结构，包括 LLM 返回的 JSON 格式、数据库存储结构、Excel 导出格式及 Pydantic Schema。

---

## 目录

1. [LLM 输出 JSON 结构](#一llm-输出-json-结构)
2. [Pydantic Schema 定义](#二pydantic-schema-定义)
3. [数据库表结构](#三数据库表结构)
4. [Excel 导出格式](#四excel-导出格式)
5. [完整输出示例](#五完整输出示例)
6. [字段约束与取值范围](#六字段约束与取值范围)

---

## 一、LLM 输出 JSON 结构

LLM 被强制要求按以下 JSON 格式输出（不能包含 Markdown 代码块标记）：

```json
{
  "requirement": "该场景对应的需求描述",
  "module": "所属模块/功能",
  "title": "用例标题",
  "case_type": "测试用例",
  "priority": "中",
  "precondition": "执行该用例的前置条件",
  "owner": "建议的负责人角色",
  "steps": [
    {"step_no": 1, "action": "第一步操作"},
    {"step_no": 2, "action": "第二步操作"}
  ],
  "expected_result": "预期结果描述",
  "test_data": "需要的测试数据"
}
```

### 字段说明

| 字段 | 类型 | 必填 | 约束 |
|------|------|------|------|
| `requirement` | string | 是 | 保持简洁，使用需求描述原文，不要额外扩展 |
| `module` | string | 是 | 所属模块/功能名称 |
| `title` | string | 是 | 用例标题，需自解释 |
| `case_type` | string | 是 | **固定值** `"测试用例"` |
| `priority` | string | 是 | 只能是 `"高"`、`"中"`、`"低"` 之一 |
| `precondition` | string | 是 | 执行该用例的前置条件 |
| `owner` | string | 是 | 建议的负责人角色 |
| `steps` | array | 是 | 步骤数组，每项必须包含 `step_no`(int) 和 `action`(string) |
| `expected_result` | string | 是 | 预期结果描述，必须可判定 |
| `test_data` | string | 是 | 需要的测试数据 |

---

## 二、Pydantic Schema 定义

### 2.1 步骤项 (`StepItem`)

```python
class StepItem(BaseModel):
    step_no: int      # 步骤序号，从 1 开始递增
    action: str       # 步骤操作描述
```

### 2.2 测试用例基础 (`TestCaseBase`)

```python
class TestCaseBase(BaseModel):
    title: str                              # 用例标题
    requirement: Optional[str] = None       # 需求描述
    module: Optional[str] = None            # 所属模块
    case_type: str = "测试用例"              # 用例类型（固定值）
    priority: str = "中"                     # 优先级
    precondition: Optional[str] = None      # 前置条件
    owner: Optional[str] = None             # 负责人
    steps: List[StepItem] = []              # 步骤列表
    expected_result: Optional[str] = None   # 预期结果
    test_data: Optional[str] = None         # 测试数据
    status: str = "草稿"                     # 用例状态
```

### 2.3 测试用例输出 (`TestCaseOut`)

```python
class TestCaseOut(TestCaseBase):
    id: int                                 # 主键
    outline_id: Optional[int] = None        # 所属大纲ID
    created_by: Optional[int] = None        # 创建者ID
    created_at: datetime                    # 创建时间
    updated_at: datetime                    # 更新时间
```

### 2.4 测试用例创建 (`TestCaseCreate`)

```python
class TestCaseCreate(TestCaseBase):
    outline_id: Optional[int] = None        # 关联大纲ID
```

### 2.5 测试用例更新 (`TestCaseUpdate`)

```python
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
```

### 2.6 测试用例列表 (`TestCaseList`)

```python
class TestCaseList(BaseModel):
    total: int
    items: List[TestCaseOut]
```

---

## 三、数据库表结构

### `test_cases` — 测试用例表

| 字段 | 类型 | 约束 | 默认值 | 说明 |
|------|------|------|--------|------|
| id | Integer | PK, index | auto | 主键 |
| outline_id | Integer | FK → test_case_outlines.id, nullable | — | 所属大纲ID |
| requirement | String(500) | nullable | — | 需求描述 |
| module | String(255) | nullable | — | 所属模块 |
| title | String(255) | NOT NULL | — | 用例标题 |
| case_type | String(50) | — | "测试用例" | 用例类型 |
| priority | String(20) | — | "中" | 优先级：高/中/低 |
| precondition | Text | nullable | — | 前置条件 |
| owner | String(100) | nullable | — | 建议负责人 |
| steps | JSON | — | `[]` | 步骤列表，`[{step_no, action}]` |
| expected_result | Text | nullable | — | 预期结果 |
| test_data | Text | nullable | — | 测试数据 |
| status | String(50) | — | "草稿" | 用例状态 |
| created_by | Integer | FK → users.id, nullable | — | 创建者 |
| created_at | DateTime | — | utcnow | 创建时间 |
| updated_at | DateTime | — | utcnow | 更新时间 |

**关系**：
- `outline` → TestCaseOutline（多对一）
- `creator` → User（多对一）

---

## 四、Excel 导出格式

### 4.1 表头（10 列）

| 序号 | 列名 | 对应字段 | 说明 |
|------|------|----------|------|
| 1 | 需求 | requirement | 需求描述 |
| 2 | 所属模块 | module | 模块/功能名称 |
| 3 | 标题 | title | 用例标题 |
| 4 | 类型 | case_type | 固定为 "测试用例" |
| 5 | 优先级 | priority | 高/中/低 |
| 6 | 前置条件 | precondition | 执行前置条件 |
| 7 | 负责人 | owner | 建议负责人角色 |
| 8 | 步骤 | steps | 多行文本，`{序号}. {操作}` 格式 |
| 9 | 预期结果 | expected_result | 预期结果描述 |
| 10 | 数据 | test_data | 测试数据 |

### 4.2 步骤列格式

`steps` 数组在 Excel 中被拼接为多行文本：

```
1. 在用户名输入框输入有效的用户名
2. 在密码输入框输入正确的密码
3. 点击"登录"按钮
```

---

## 五、完整输出示例

### 5.1 LLM 返回的原始 JSON

```json
{
  "requirement": "用户登录功能",
  "module": "用户认证模块",
  "title": "使用正确的用户名和密码登录，验证登录成功",
  "case_type": "测试用例",
  "priority": "高",
  "precondition": "用户已注册且账号状态正常，系统可正常访问",
  "owner": "测试工程师",
  "steps": [
    {"step_no": 1, "action": "打开登录页面"},
    {"step_no": 2, "action": "在用户名输入框输入已注册的有效用户名"},
    {"step_no": 3, "action": "在密码输入框输入对应的正确密码"},
    {"step_no": 4, "action": "点击【登录】按钮"}
  ],
  "expected_result": "登录成功，页面跳转至系统首页，右上角显示当前用户名",
  "test_data": "用户名：testuser01，密码：Test@1234"
}
```

### 5.2 Pydantic 序列化后的对象

```python
TestCaseOut(
    id=1,
    outline_id=12,
    title="使用正确的用户名和密码登录，验证登录成功",
    requirement="用户登录功能",
    module="用户认证模块",
    case_type="测试用例",
    priority="高",
    precondition="用户已注册且账号状态正常，系统可正常访问",
    owner="测试工程师",
    steps=[
        StepItem(step_no=1, action="打开登录页面"),
        StepItem(step_no=2, action="在用户名输入框输入已注册的有效用户名"),
        StepItem(step_no=3, action="在密码输入框输入对应的正确密码"),
        StepItem(step_no=4, action="点击【登录】按钮"),
    ],
    expected_result="登录成功，页面跳转至系统首页，右上角显示当前用户名",
    test_data="用户名：testuser01，密码：Test@1234",
    status="草稿",
    created_by=1,
    created_at=datetime(2026, 6, 9, 10, 30, 0),
    updated_at=datetime(2026, 6, 9, 10, 30, 0),
)
```

### 5.3 Excel 行示例

| 需求 | 所属模块 | 标题 | 类型 | 优先级 | 前置条件 | 负责人 | 步骤 | 预期结果 | 数据 |
|------|----------|------|------|--------|----------|--------|------|----------|------|
| 用户登录功能 | 用户认证模块 | 使用正确的用户名和密码登录，验证登录成功 | 测试用例 | 高 | 用户已注册且账号状态正常，系统可正常访问 | 测试工程师 | 1. 打开登录页面<br>2. 在用户名输入框输入已注册的有效用户名<br>3. 在密码输入框输入对应的正确密码<br>4. 点击【登录】按钮 | 登录成功，页面跳转至系统首页，右上角显示当前用户名 | 用户名：testuser01，密码：Test@1234 |

---

## 六、字段约束与取值范围

### 6.1 `priority`（优先级）

| 值 | 含义 | 使用场景 |
|----|------|----------|
| `高` | 核心功能、阻塞性缺陷风险 | 主流程、关键业务规则 |
| `中` | 重要功能、一般性缺陷风险 | 常规功能验证 |
| `低` | 次要功能、边缘场景 | 异常分支、UI/体验类 |

### 6.2 `case_type`（用例类型）

| 值 | 说明 |
|----|------|
| `测试用例` | **固定值**，当前系统只生成此类型 |

### 6.3 `status`（用例状态）

| 值 | 说明 |
|----|------|
| `草稿` | 默认值，刚生成待评审 |
| `就绪` | 评审通过，可执行 |
| `已执行` | 已运行过测试 |
| `废弃` | 不再适用的用例 |

> 注：`status` 字段当前由数据库默认 `"草稿"`，前端/业务层可按需扩展其他状态值。

### 6.4 `steps` 数组规范

| 字段 | 类型 | 约束 |
|------|------|------|
| `step_no` | integer | 从 1 开始连续递增，不允许重复、不允许跳号 |
| `action` | string | 动宾结构，描述具体操作，避免模糊词（如"正常操作"） |

**示例**：
```json
[
  {"step_no": 1, "action": "打开浏览器，访问登录页面 URL"},
  {"step_no": 2, "action": "在【用户名】输入框输入已注册的有效用户名 testuser01"},
  {"step_no": 3, "action": "在【密码】输入框输入对应密码 Test@1234"},
  {"step_no": 4, "action": "点击【登录】按钮"}
]
```

### 6.5 生成质量要求（Prompt 层约束）

| 约束项 | 规则 |
|--------|------|
| 原子性 | 单个用例只验证一个测试点 |
| 可判定性 | `expected_result` 必须包含明确的判定标准，禁止"正常"、"正确"等模糊词 |
| 步骤上限 | 建议不超过 5 步，避免复合用例 |
| 数据独立性 | `test_data` 应独立、可替换，避免硬编码依赖 |
| 标题规范 | 动宾结构或条件-结果结构，如"使用错误密码登录，验证登录失败" |

---

## 附录：数据流图

```text
LLM 生成 JSON
    │
    ▼
┌─────────────────┐
│  JSON 解析       │  ← generate_test_case() 调用 json.loads()
│  (含容错清洗)    │
└────────┬────────┘
         │ dict
         ▼
┌─────────────────┐
│  数据库存储       │  ← TestCase 模型（当前未在生成流程中自动创建）
│  test_cases 表   │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  Excel 导出      │  ← _build_excel() 将 cases 列表写入 .xlsx
│  10列标准格式    │
└─────────────────┘
```

---

*文档生成时间：2026-06-09*
*版本：v1.0（包含 RAG 知识库增强）*
