# 数据加工流程 × 多 Agent 协同

## 副标题
基于 RAG + Skills + Rules + LLM 的测试用例生成平台

## 核心流水线

ParserAgent → PlannerAgent → RetrieverAgent → GeneratorAgent ↔ ReviewerAgent → FormatterAgent

## 页面 1：整体流程概览

### 标题
数据加工流程 × 多 Agent 协同

### 副标题
基于 RAG + Skills + Rules + LLM 的测试用例生成平台

### 内容
8 个流程卡片按流水线排列：

1. **源文档上传** — ParserAgent
2. **测试大纲解析** — ParserAgent
3. **RAG 知识检索** — RetrieverAgent
4. **Skills 专业赋能** — GeneratorAgent
5. **Rules 规则校验** — ReviewerAgent
6. **LLM 智能生成** — GeneratorAgent
7. **结构化输出** — FormatterAgent
8. **Excel 标准导出** — FormatterAgent

底部展示完整 Agent 协作流水线，突出 ReviewerAgent 的循环门控机制（最多 2 轮生成-评审循环）。

## 页面 2：前半段流程详解（步骤 1-4）

### 标题
数据加工前半段：输入解析与知识增强

### 步骤 1：源文档上传
- **负责 Agent**：ParserAgent
- **输入**：用户在测试大纲管理页面上传 XMind、Markdown、Word、Excel、CSV 或纯文本文件
- **处理**：文件保存到 TestCaseOutline.source_file，创建 TestCaseGenerationRun 运行记录，返回 run_id 供前端轮询
- **输出**：异步生成任务启动，原始文档进入 sources/ 目录
- **协作价值**：为后续所有 Agent 提供统一输入入口，屏蔽文件格式差异

### 步骤 2：测试大纲解析
- **负责 Agent**：ParserAgent
- **输入**：上一步上传的源文档
- **处理**：testcase_service.parse_outline() 按格式分发解析
  - XMind：树状节点解析，二级节点作为需求，叶子节点作为测试场景
  - Markdown/TXT：按标题层级切分场景
  - DOCX：提取段落和表格
  - XLSX/CSV：按行解析为场景列表
- **输出**：state.scenes（结构化场景列表）
- **协作价值**：把非结构化文档转换为统一格式，是整条链路的“入口闸机”

### 步骤 3：RAG 知识检索
- **负责 Agent**：RetrieverAgent
- **输入**：state.scenes 中 need_retrieval=true 的场景
- **处理**：PlannerAgent 先判断每个场景是否需要检索，RetrieverAgent 按场景查询 RAG 知识库
  - rag_service.py 提供检索服务
  - retrieval/registry.py 支持 dense / dense_rerank / hybrid 三种策略
  - 向量库：ChromaDB + Ollama embedding
- **输出**：state.knowledge[scene_index]（每个场景对应的业务上下文）
- **协作价值**：为生成环节补充业务知识，避免“凭记忆瞎编”

### 步骤 4：Skills 专业赋能
- **负责 Agent**：GeneratorAgent
- **输入**：用户选中的 Skill 集合
- **处理**：testcase_service._load_skills_content() 加载 Skill 内容并追加到 system prompt
  - test-case-generator：测试用例生成专家
  - test-case-reviewer：测试用例评审专家
  - test-case-optimizer：测试用例优化专家
  - test-outline-parser：测试大纲解析专家
- **输出**：带领域专家经验的生成上下文
- **协作价值**：把可配置、可版本化的专家经验注入 LLM 生成过程

## 页面 3：后半段流程详解（步骤 5-8）

### 标题
数据加工后半段：生成、校验与交付

### 步骤 5：Rules 规则校验
- **负责 Agent**：ReviewerAgent
- **输入**：GeneratorAgent 生成的测试用例
- **处理**：先执行硬规则校验，再调用 LLM 深度评审
  - 规则来源：test_case_rule_templates 表 或 TEST_CASE_RULES_PATH 默认文件
  - 检查项：重复标题、空步骤、模糊预期结果、数量偏差、非法优先级
- **输出**：ReviewReport（passed + suggestions）
- **协作价值**：作为质量门控，未通过的场景反馈给 GeneratorAgent 重试，形成生成-评审循环

### 步骤 6：LLM 智能生成
- **负责 Agent**：GeneratorAgent
- **输入**：state.scenes + state.plan + state.knowledge + state.reviews
- **处理**：按场景并行生成测试用例，使用 async Semaphore 控制并发
  - 模型接口：rag_service.llm_gen
  - 结构化输出：get_structured_llm 绑定 Pydantic schema
  - 核心函数：testcase_service.generate_test_case()
- **输出**：state.cases[scene_index]（每个场景的测试用例列表）
- **协作价值**：作为“执行者”，按上游 Agent 的作战计划创造性生成用例

### 步骤 7：结构化输出
- **负责 Agent**：FormatterAgent
- **输入**：所有 scene 生成的 cases
- **处理**：
  - 全局去重：_deduplicate_cases_global()
  - 清洗校验：_validate_and_clean_cases() 过滤占位符、空步骤、非法优先级
  - 落库：批量写入 test_cases 表
  - 状态更新：TestCaseOutline.status = "generated"
  - grounding score 计算：低匹配度标记为 unmatched 供人工复核
- **输出**：final_cases + 更新后的大纲状态
- **协作价值**：把多 Agent 协作的“中间产物”变成可沉淀、可审计的最终数据

### 步骤 8：Excel 标准导出
- **负责 Agent**：FormatterAgent
- **输入**：final_cases
- **处理**：按企业 Excel 规范导出，字段包括：
  - 需求编号 / 需求描述
  - 用例编号 / 用例标题
  - 前置条件 / 测试步骤 / 预期结果
  - 优先级 / 测试类型 / 创建人 / 创建时间
- **输出**：excel_path，前端通过轮询 GET /testcases/generation-runs/{run_id} 获取下载链接
- **协作价值**：最终交付物，凝聚 Parser → Planner → Retriever → Generator → Reviewer → Formatter 全部 Agent 的工作成果

## 设计要求

- 3 页幻灯片，16:9 比例
- 风格与原 PPT 一致：白色背景、蓝色主色、深色文字、MiSans/微软雅黑字体
- 页面 1：8 个流程卡片 + Agent 流水线（类似原 PPT 流程图风格）
- 页面 2-3：每个流程用信息卡片详细展开，2×2 网格布局
- 用箭头体现数据流向和 ReviewerAgent 循环门控
- 不使用 AI/网络图片，纯矢量可编辑图形
