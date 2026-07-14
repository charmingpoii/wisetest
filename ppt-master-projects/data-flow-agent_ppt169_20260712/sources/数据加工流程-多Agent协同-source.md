# 数据加工流程 × 多 Agent 协同

## 副标题
基于 RAG + Skills + Rules + LLM 的测试用例生成平台

## 核心流水线

ParserAgent → PlannerAgent → RetrieverAgent → GeneratorAgent ↔ ReviewerAgent → FormatterAgent

## 8 个数据加工流程

### 步骤 1：源文档上传
- 负责 Agent：ParserAgent
- 动作：用户在测试大纲管理页面上传 XMind、Markdown、Word、Excel 或纯文本
- 输出：TestCaseOutline 记录 + source_file 字段

### 步骤 2：测试大纲解析
- 负责 Agent：ParserAgent
- 动作：把非结构化文档转换为结构化 scenes 列表
- 技术：testcase_service.parse_outline() 按格式分发解析
- 输出：state.scenes

### 步骤 3：RAG 知识检索
- 负责 Agent：RetrieverAgent
- 动作：PlannerAgent 判断 need_retrieval 后，按 scene 查询 RAG 知识库
- 技术：rag_service.py + retrieval/registry.py（dense / dense_rerank / hybrid）
- 输出：state.knowledge

### 步骤 4：Skills 专业赋能
- 负责 Agent：GeneratorAgent
- 动作：把选中的 Skill（test-case-generator / reviewer / optimizer / outline-parser）追加到 system prompt
- 输出：带领域专家经验的生成上下文

### 步骤 5：Rules 规则校验
- 负责 Agent：ReviewerAgent
- 动作：硬规则门控，检查重复标题、空步骤、模糊预期结果、数量偏差、非法优先级
- 输出：ReviewReport + 重试建议

### 步骤 6：LLM 智能生成
- 负责 Agent：GeneratorAgent
- 动作：按 scene 并行生成测试用例，结合 scenes / plan / knowledge / reviews
- 输出：state.cases

### 步骤 7：结构化输出
- 负责 Agent：FormatterAgent
- 动作：全局去重、清洗校验、写入 test_cases 表、计算 grounding score
- 输出：final_cases + 更新大纲状态

### 步骤 8：Excel 标准导出
- 负责 Agent：FormatterAgent
- 动作：按企业 Excel 规范导出，包含需求编号、用例标题、步骤、预期结果、优先级等
- 输出：excel_path

## 设计要求

- 一页幻灯片，16:9 比例
- 深色科技风格背景
- 8 个流程用卡片展示，按流水线顺序排列
- 用箭头体现 Agent 协同和数据流向
- 突出 ReviewerAgent 的循环门控机制
- 底部展示完整 Agent 流水线
