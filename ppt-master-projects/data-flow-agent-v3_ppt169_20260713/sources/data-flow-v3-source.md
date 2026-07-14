# 数据加工流程 × 多 Agent 协同（v3 · 9 流程版）

## 副标题
基于 RAG + Skills + Rules + LLM 的测试用例生成平台

## 设计说明

按用户最新要求：
- **Parser（解析）** 和 **Formatter（格式化）** 不直接调用 LLM，因此不作为 Agent，归为输入/输出处理模块
- **PlannerAgent、RetrieverAgent、GeneratorAgent、ReviewerAgent** 保留 Agent 称谓
- 流程扩展为 9 步，把 PlannerAgent 的「生成策略规划」独立出来

## 核心流水线

输入处理 → PlannerAgent → RetrieverAgent → GeneratorAgent ↔ ReviewerAgent → 输出处理

## 9 个数据加工流程

### 01 源文档上传
- **模块**：输入处理
- 用户在测试大纲管理页面上传 XMind、Markdown、Word、Excel、CSV 或纯文本
- 创建 TestCaseOutline 记录和 TestCaseGenerationRun 运行记录
- 返回 run_id 供前端轮询，原始文档进入 sources/

### 02 测试大纲解析
- **模块**：输入处理
- 把非结构化文档转换为结构化 scenes 列表
- testcase_service.parse_outline() 按格式分发解析
- 输出 state.scenes

### 03 生成策略规划
- **Agent**：PlannerAgent
- 输入 state.scenes
- 制定每个场景的生成策略：目标用例数、覆盖维度、优先级分布、是否需要 RAG 检索
- 通过结构化 LLM 调用 ScenePlanOutput 输出方案
- 输出 state.plan

### 04 RAG 知识检索
- **Agent**：RetrieverAgent
- 输入 PlannerAgent 标记 need_retrieval 的场景
- 查询 RAG 知识库：rag_service + retrieval/registry（dense / dense_rerank / hybrid）
- 向量库 ChromaDB + Ollama embedding
- 输出 state.knowledge

### 05 Skills 专业赋能
- **Agent**：GeneratorAgent（生成前准备）
- 加载用户选中的 Skill：test-case-generator / reviewer / optimizer / outline-parser
- 把 Skill 内容追加到 system prompt
- 输出带领域专家经验的生成上下文

### 06 LLM 智能生成
- **Agent**：GeneratorAgent
- 输入：scenes + plan + knowledge + reviews + Skills + Rules
- 按场景并行调用 LLM 生成测试用例
- 输出 state.cases

### 07 Rules 规则校验
- **Agent**：ReviewerAgent
- 输入 GeneratorAgent 生成的测试用例
- 先执行用户自定义 Rules 的硬规则校验
- 再调 LLM 做深度评审
- 输出 ReviewReport，未通过场景反馈 GeneratorAgent 重试

### 08 结构化输出
- **模块**：输出处理
- 输入所有 scene 生成的 cases
- 全局去重、清洗校验、写入 test_cases 表、更新大纲状态、计算 grounding score
- 输出 final_cases

### 09 Excel 标准导出
- **模块**：输出处理
- 输入 final_cases
- 按企业 Excel 规范导出
- 输出 excel_path

## 页面结构

### 页面 1：9 流程总览
- 标题：数据加工流程 × 多 Agent 协同
- 9 个流程卡片，按流水线排列
- 底部流水线：输入处理 → PlannerAgent → RetrieverAgent → GeneratorAgent ↔ ReviewerAgent → 输出处理
- 突出 ReviewerAgent 循环门控

### 页面 2：输入解析与策略规划（步骤 1-3）
- 01 源文档上传
- 02 测试大纲解析
- 03 生成策略规划（PlannerAgent）

### 页面 3：知识增强与智能生成（步骤 4-6）
- 04 RAG 知识检索（RetrieverAgent）
- 05 Skills 专业赋能（GeneratorAgent 准备）
- 06 LLM 智能生成（GeneratorAgent）

### 页面 4：校验与交付（步骤 7-9）
- 07 Rules 规则校验（ReviewerAgent）
- 08 结构化输出
- 09 Excel 标准导出

## 设计要求

- 4 页幻灯片，16:9 比例
- 风格与 v2 / 原 PPT 一致：白色背景、蓝色主色 #195FEF、深色文字
- 非 Agent 模块用灰色/中性标签，Agent 用彩色标签
- 纯矢量可编辑图形
