本页详细展开前 4 个流程：
- 源文档上传：ParserAgent 接收用户上传的多格式文件，创建异步生成任务；
- 测试大纲解析：ParserAgent 把非结构化文档转换为结构化 scenes 列表；
- RAG 知识检索：RetrieverAgent 按 PlannerAgent 的决策，为需要补充业务知识的场景检索 RAG 上下文；
- Skills 专业赋能：GeneratorAgent 在生成前加载用户选中的 Skill，把专家经验注入 system prompt。