# Speaker Notes

## Page 1: 数据加工流程 × 多 Agent 协同

本页展示基于 RAG + Skills + Rules + LLM 的测试用例生成平台的数据加工流程。

8 个流程对应 6 个 Agent 的协同工作：
- ParserAgent 负责源文档上传与测试大纲解析，将非结构化输入转换为结构化场景；
- PlannerAgent 制定生成策略；
- RetrieverAgent 按需检索 RAG 知识库补充业务上下文；
- GeneratorAgent 结合 Skills 提示增强与 LLM 生成测试用例；
- ReviewerAgent 执行 Rules 规则校验，与 GeneratorAgent 形成最多 2 轮的质量门控循环；
- FormatterAgent 完成结构化输出、全局去重、数据库落地与 Excel 标准导出。

底部流水线完整呈现了 Agent 之间的协作关系。
