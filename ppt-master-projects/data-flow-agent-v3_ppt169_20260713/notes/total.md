# Speaker Notes

## Page 1: 数据加工流程 × 多 Agent 协同

本页展示 9 个数据加工流程的总览。Parser 和 Formatter 作为输入/输出处理模块，不直接调用 LLM，因此不作为 Agent。核心 Agent 包括 PlannerAgent、RetrieverAgent、GeneratorAgent 和 ReviewerAgent。GeneratorAgent 与 ReviewerAgent 之间形成最多 2 轮生成-评审循环。

## Page 2: 输入解析与策略规划

- 源文档上传：用户上传多格式文件，创建异步生成任务；
- 测试大纲解析：把非结构化文档转换为结构化 scenes；
- 生成策略规划：PlannerAgent 制定每个场景的生成策略。

## Page 3: 知识增强与智能生成

- RAG 知识检索：RetrieverAgent 按需补充业务上下文；
- Skills 专业赋能：GeneratorAgent 加载用户自定义 Skill 注入 system prompt；
- LLM 智能生成：GeneratorAgent 按场景并行生成测试用例。

## Page 4: 校验与交付

- Rules 规则校验：ReviewerAgent 执行硬规则校验和 LLM 深度评审；
- 结构化输出：输出处理模块完成去重、清洗、落库；
- Excel 标准导出：输出处理模块按企业规范导出最终文件。
