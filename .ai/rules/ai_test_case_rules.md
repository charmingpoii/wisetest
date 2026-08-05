---
kind: testcase_rule
config_version: 1
execution_config:
  version: 1
  count_policy:
    mode: adaptive
    per_scene: null
    total: null
  methodologies:
    - method_id: boundary_value
      enabled: true
      apply_when: has_boundary_input
      params:
        max_target_fields: 1
        include_min: true
        include_max: true
    - method_id: equivalence_partition
      enabled: true
      apply_when: has_classifiable_input
      params:
        valid_representatives_per_class: 1
        invalid_representatives_per_class: 1
    - method_id: state_transition
      enabled: true
      apply_when: has_state_change
      params:
        normal_paths: 1
        illegal_paths: 1
    - method_id: minimal_combination
      enabled: true
      apply_when: has_multiple_independent_factors
      params:
        strategy: pairwise
  coverage:
    required: [functional, positive, negative]
    conditional:
      - dimension_id: boundary
        apply_when: has_boundary_input
      - dimension_id: permission
        apply_when: has_auth_or_roles
      - dimension_id: state_transition
        apply_when: has_state_change
    optional: [compatibility, performance, data_consistency]
  output:
    max_steps: 5
    deduplicate: true
    dedup_threshold: 0.72
    required_fields:
      - requirement
      - module
      - title
      - case_type
      - priority
      - precondition
      - owner
      - steps
      - expected_result
      - test_data
      - scene_index
    optional_fields: []
    allowed_priorities: [high, medium, low]
    forbid_vague_expected_results: true
  model:
    temperature: 0.2
  failure_policy:
    max_retries: 2
    exact_count_failure: partial_failed
---

# 系统默认测试用例生成规则

本模板是测试用例生成的全局执行契约。结构化配置由系统确定性执行，本节只补充语义说明。

## 生成原则

- 每条用例只验证一个清晰的测试目标。
- 优先覆盖业务闭环、可判定的异常行为和真实风险，避免为凑数量重复改写标题。
- 信息不足时明确标记待确认项，不虚构接口、字段、角色或业务状态。
- 边界值只聚焦最关键的目标字段；等价类每类使用最少代表值。
- 多因素组合优先使用最小充分组合，避免穷举全部排列。

## 输出要求

- 标题使用“条件或动作 + 预期结果”的可识别结构。
- 步骤必须具体、可执行，并与预期结果一一对应。
- 预期结果必须可观察、可比较、可判定，不使用“正常”“成功”“失败”等孤立模糊词。
- 测试数据应独立列出，便于替换和复用。
- 优先级根据业务影响、发生概率和故障可恢复性确定。

## 数量说明

默认采用自适应数量。生成任务可以临时覆盖为每测试点一条、固定每测试点数量或固定总数；Skill 不能改变数量预算。
