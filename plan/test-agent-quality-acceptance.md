# 模型接入与用例质量验收

入口：测试用例生成页 → 生成模型；新建、整批重生成、单条及测试点修订均可选择模型。
平台默认模型读取服务端 LLM_BASE_URL / LLM_MODEL / LLM_API_KEY。
在「生成模型」中填写服务商 Base URL、模型 ID 和 API Key，并选择 Chat Completions 或 Responses。保存后运行连接检查，服务需返回有效的结构化 JSON。生成页只列出启用且通过当前配置检查的连接。
Responses 使用 Bearer 认证和流式完整响应，发送 `store: false`。支持填写模型 ID 或读取供应商模型目录，并配置受限的自定义 `X-` 请求头。Anthropic 原生协议及模型工具调用不在当前支持范围内。

自定义密钥依赖 SECRET_KEY 加密，请保持部署和 Worker 的 SECRET_KEY 一致并备份；轮换后需重新录入连接密钥。
私有模型部署：在 backend/.env 配置 MODEL_CONNECTION_ALLOWED_PRIVATE_HOSTS（逗号分隔的精确主机名），重建 API 与 testcase Worker。
默认拒绝私网和非 HTTPS 公网地址，不跟随重定向；生产部署还应使用出口网络策略约束模型访问目标。

生成任务保存连接修订号及非敏感模型快照。Worker 执行时重新授权；连接修改或停用会拒绝旧任务，不自动切换模型。
机器评审失败、缺失或约束证据不足时保留结果并标记待处理。生成和修订均进入人工待评审状态。
运行详情提供质量报告下载、场景到用例矩阵、原文需求表、精确引用和待确认问题。场景覆盖以解析得到的测试点为分母。原文需求覆盖以独立拆解出的需求与待确认项为分母，证据须来自通过评审且最终保留的用例。完整性由人工对照原文确认。

## 真实质量对照

准备 30–50 份脱敏真实需求，覆盖权限、数值边界、状态迁移、多角色和文档冲突。
由测试负责人独立标注 requirement_ids，再盲评各模型及竞品结果。
同一样本、同一规则和输入预算下对照，不把生成场景本身当作需求真值。
标注文件为 JSON 数组，每项包含 sample_id、model、reviewer、requirement_ids、covered_requirement_ids、case_count、executable_case_count、unsupported_case_count、duplicate_case_count。
用 `python scripts/evaluate_testcase_quality.py annotations.json` 汇总需求覆盖率、可执行率、无依据断言率和重复率。
比较时核对输出 sample_ids 一致；多人评分先裁决为一份最终标签。尚未完成这套人工对照前，不宣称达到 WorkBuddy 或 Harness 的质量。

## 当前边界

已实现任务隔离、多模型协议适配、评审失效保护、人工审批分离和质量报告。
评测脚本可续跑已提交的任务。单个 Agent 任务的阶段断点恢复、非兼容供应商协议、真实业务需求的独立人工标注与竞品质量对照仍待验收。工程样本及运行方式见 [质量回归说明](../benchmarks/testcase_quality/README.md)。
单条及单测试点修订执行结构和内容校验并进入人工待审；整批生成执行规划、深度评审和定向修复循环。
