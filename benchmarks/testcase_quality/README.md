# 测试用例质量回归

`suite.json` 包含 32 个明确标记为 `synthetic_engineering_fixture` 的工程样本，覆盖数值边界、权限、状态、并发、查询、上传、认证和数据一致性。它们用于重复发现回归，不代表真实客户 PRD，也不是独立人工标注的竞品基准。

从应用登录会话取得访问令牌，在本机环境变量 `BENCHMARK_ACCESS_TOKEN` 中设置，勿提交令牌。运行：

```powershell
python scripts/run_testcase_benchmark.py --connection-id 1 --limit 1 --output .tmp-benchmark-results.json
```

默认只实际生成一份，扩大到 32 份须显式使用 `--limit 32`，会调用收费模型。省略 `--connection-id` 使用平台内置模型。超时后重跑相同命令会继续查询已保存的运行；修改样本、API 地址或评审轮数需换输出文件。结果记录原文、参考检查项、模型快照、运行状态、机器报告及完整用例；不保存访问令牌。不要把模型返回 completed 当成业务质量达标。

人工评审需根据原文独立确认需求 ID，并填写 `scripts/evaluate_testcase_quality.py` 约定的标签：sample_id、model、reviewer、requirement_ids、covered_requirement_ids、case_count、executable_case_count、unsupported_case_count、duplicate_case_count。`human_annotations` 默认空值，不自动产生人工评分。

对照 WorkBuddy、Harness 或其他 Agent 时，使用相同原文、可用资料与评审标准，由评审人隐去工具来源后检查结果。先解决多评审人的分歧，再汇总：

```powershell
python scripts/evaluate_testcase_quality.py annotations.json
```

真实业务验收仍按 [验收规范](../../plan/test-agent-quality-acceptance.md) 收集 30–50 份有权限使用的独立业务样本。不要将本目录的参考检查项称为人工标注真值。
