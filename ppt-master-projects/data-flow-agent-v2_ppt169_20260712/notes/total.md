# Speaker Notes

## Page 1: 数据加工流程 × 多 Agent 协同

本页是整体流程概览，展示基于 RAG + Skills + Rules + LLM 的测试用例生成平台的 8 个数据加工流程，以及 6 个 Agent 的协作关系。流程按顺序从源文档上传开始，经过解析、检索、赋能、校验、生成、结构化输出，最终导出为 Excel。ReviewerAgent 与 GeneratorAgent 之间形成最多 2 轮的质量门控循环。

## Page 2: 数据加工前半段：输入解析与知识增强

本页详细展开前 4 个流程：
- 源文档上传：ParserAgent 接收用户上传的多格式文件，创建异步生成任务；
- 测试大纲解析：ParserAgent 把非结构化文档转换为结构化 scenes 列表；
- RAG 知识检索：RetrieverAgent 按 PlannerAgent 的决策，为需要补充业务知识的场景检索 RAG 上下文；
- Skills 专业赋能：GeneratorAgent 在生成前加载用户选中的 Skill，把专家经验注入 system prompt。

## Page 3: 数据加工后半段：生成、校验与交付

本页详细展开后 4 个流程：
- Rules 规则校验：ReviewerAgent 执行硬规则校验和 LLM 深度评审；
- LLM 智能生成：GeneratorAgent 按场景并行生成测试用例；
- 结构化输出：FormatterAgent 完成去重、清洗、落库和 grounding score 计算；
- Excel 标准导出：FormatterAgent 按企业规范导出最终 Excel 文件。
