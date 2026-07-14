本页详细展开后 4 个流程：
- Rules 规则校验：ReviewerAgent 执行硬规则校验和 LLM 深度评审；
- LLM 智能生成：GeneratorAgent 按场景并行生成测试用例；
- 结构化输出：FormatterAgent 完成去重、清洗、落库和 grounding score 计算；
- Excel 标准导出：FormatterAgent 按企业规范导出最终 Excel 文件。