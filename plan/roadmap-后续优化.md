# 测试用例生成 — 后续优化路线图

> 来源：`plan/0629.md` 质量分析。本文件记录**未纳入本周迭代**的优化项，按优先级排期，方便后续读取与认领。
> 本周迭代（审批流完善 + 单条/单测试点重新生成）已纳入 P0 中与审批流强耦合的两项：
> - **#3 重新生成清理旧用例**（硬依赖：避免叠加「导出按 DB 重建」后出现重复用例）
> - **#2 轻量质量门禁**（配合「默认通过」：拦截占位/空步骤/非法字段）

---

## 核心结论（背景）

当前生成质量不高，主要是**链路设计问题**而非模型能力：前置场景抽取丢上下文、RAG 检索偏弱、LLM 输出后缺质量门禁、重新生成积累重复数据。

---

## 全局去重（跨 scene）

- **问题**：原 `_deduplicate_cases` 只在单个 scene 内按标题去重，不同 scene 之间可能生成语义重复的用例。
- **方向**：全部场景生成完成、入库前，再跑一轮跨场景全局去重，基于 `title + expected_result` 综合相似度，避免误删不同场景下标题相近但测试点不同的用例。
- **位置**：`testcase_service.py` `_deduplicate_cases_global` + `generate_test_cases_for_outline` 入库前调用。
- **状态**：✅ 已完成。

---

## P1 — 增强生成质量与业务上下文

### #1 场景抽取完整结构化
- **问题**：非 XMind 文本大纲只让 LLM 返回字符串数组，`requirement/iteration_version` 被硬编码为 None，需求/模块/版本层级全丢；后续生成只能猜模块和业务语义，易产泛化用例。
- **影响**：审批页左侧树按 `requirement` 分组，文本大纲下全部落「未分组」，分组导航失效。
- **方向**：`_extract_scenes_from_text` 改为返回 `scene / requirement / module / iteration_version` 结构对象。
- **位置**：`backend/app/services/testcase_service.py` `_extract_scenes_from_text`（约 L125-191）。

### #4 RAG 按场景检索
- **问题**：知识库 query 只用 `title + supplement`，未纳入各 scene，也不是按 scene 检索；拿不到真正相关业务规则，或一份全局上下文套所有场景。
- **方向**：query 纳入 scene 列表，最好按 scene 检索相关 chunk。
- **位置**：`testcase_service.py` `_fetch_knowledge_context` / 批量生成 query 构造（约 L733-738）。

### #5 数量预算修正
- **问题**：`expected_total_count // len(scenes)` 整除。20 条 / 6 场景 → 每场景封顶 3，总数上限 18；总数 < 场景数 → 每场景 1 条又超量。
- **方向**：按场景分配余数；记录「目标数量」与「实际生成数量」差异。
- **位置**：`testcase_service.py`（约 L727-731）。

### #6 默认规则与生成 prompt 统一
- **问题**：规则文件要求边界值全覆盖（最小/最大/空/0/负数/超长），生成 prompt 又要求只选最关键输入的 2 个边界值；模型在「全面」与「精选」间摇摆。
- **方向**：统一覆盖策略，避免互相打架。
- **位置**：`.ai/rules/ai_test_case_rules.md`（约 L5） 与 `testcase_service.py`（约 L531）。

---

## P2 — 工程化与可观测性

### #9 生成用低温独立 LLM 实例
- **问题**：`LLM_TEMPERATURE` 固定 0.7，且聊天与用例生成共用同一 LLM 实例；结构化 JSON 生成应低温、强约束、可重试。
- **位置**：`backend/app/core/config.py`（约 L26）、`rag_service.py`（约 L124）。
- **状态**：✅ 已完成（新增 `LLM_GEN_TEMPERATURE` 与 `RAGService.llm_gen`，抽取/生成改用低温实例）。

### #7 XMind 旧格式（content.xml）兼容
- **问题**：`parse_outline` 对 `.xmind` 先走 `rag_service.load_document`，而 `load_xmind_document` 只读 `content.json`；旧版仅含 `content.xml` 时会因 content 为空提前 return，走不到 `_parse_xmind_hierarchy`（其本身支持 content.xml）。
- **方向**：`.xmind` 直接走层级解析，不经 content 空判提前返回。
- **位置**：`rag_service.py`（约 L80）、`testcase_service.py` `parse_outline`（约 L206-227）。
- **状态**：✅ 已完成（`.xmind` 跳过 `load_document`，直接调用 `_parse_xmind_hierarchy`）。

### #8 进度展示口径修正
- **问题**：后端 `generated_count` 是已生成「用例数」，前端用它除以 `total_scenes`（场景数）；一个 scene 多条用例时进度可超 100%。
- **位置**：`testcase_service.py`（约 L782）、`frontend/src/pages/TestCaseManage/index.tsx`（约 L323）。
- **状态**：✅ 已完成（新增 `processed_scenes`，进度按场景口径展示）。

### 质量指标看板
- 场景覆盖率、重复率、字段完整率、驳回率、预期结果可判定率（可复用本周轻量门禁的过滤计数）。
- **状态**：✅ 已完成基础版（Dashboard 新增 7 个质量指标卡片）。

### 自动化测试补齐
- 当前仓库基本无自动化测试文件。优先覆盖：大纲解析、生成质量门禁、重生成清理等核心链路。

---

## 服务拆分（轻量化）

`testcase_service.py`（861 行）职责过多，按职责拆分（**本周功能合并后单独提交**）：

| 新模块 | 职责 |
|---|---|
| `testcase_parsing.py` | `parse_outline` / XMind 层级解析 / 文本场景抽取 |
| `testcase_generation.py` | `generate_test_case` / retry / 批量编排 / 质量门禁 |
| `testcase_export.py` | `_build_excel` / `read_excel_preview` / `rebuild_outline_excel` |
| `testcase_rules.py` | rules + skills 加载 |

`testcase_service.py` 保留为门面（re-export），避免改动调用方 import。

---

## 优先级总览

| 优先级 | 项 | 是否完成 |
|---|---|---|
| P0 | #3 重生成清理旧用例 | ✅ |
| P0 | #2 轻量质量门禁 | ✅ |
| P0 | #1 场景结构化（完整版） | ✅ |
| P0 | 全局去重（跨 scene） | ✅ |
| P1 | #4 RAG 按场景检索 | ✅ |
| P1 | #5 数量预算修正 | ✅ |
| P1 | #6 规则/prompt 统一 | ✅ |
| P2 | #9 低温独立实例 | ✅ |
| P2 | #7 XMind content.xml | ✅ |
| P2 | #8 进度口径修正 | ✅ |
| P2 | 质量指标看板 | ✅ |
| P2 | 自动化测试 | ⏳ |
| — | service 拆分轻量化 | ⏳ |
