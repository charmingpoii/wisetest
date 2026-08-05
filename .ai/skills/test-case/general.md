---
kind: testcase_skill
config_version: 1
execution_config:
  version: 1
  category: general
  priority: 100
  match:
    modules: []
    keywords: []
    scene_types: [general]
    predicates: []
  checks:
    - check_id: happy_path
      required: true
      apply_when: always
      params: {}
    - check_id: negative_path
      required: true
      apply_when: always
      params:
        categories: [invalid_input, permission_error, business_conflict, duplicate_submission, network_interruption]
    - check_id: edge_cases
      required: true
      apply_when: has_input_or_resource_limit
      params:
        categories: [empty, min_length, max_length, zero, negative, very_large, concurrency, resource_exhaustion]
    - check_id: state_flow
      required: true
      apply_when: has_state_change
      params:
        require_normal_flow: true
        illegal_transitions: 1
  retrieval:
    enabled: true
    top_k: 8
    query_suffixes: [业务规则, 异常处理, 状态流转]
---

# 通用测试技能

本技能提供所有测试场景的基础检查配方，推荐以 `global` 范围使用。

## 检查重点

- Happy Path：覆盖用户完成核心业务目标的最短完整闭环。
- Negative Path：覆盖无效输入、权限异常、业务冲突、重复提交和网络中断。
- Edge Cases：存在输入或资源限制时，选择有业务意义的边界代表值。
- State Flow：存在状态变化时，覆盖正常流转和至少一条非法跳转。

专项 Skill 应在本基线上增强；相同检查项由系统合并，不重复增加用例数量。
