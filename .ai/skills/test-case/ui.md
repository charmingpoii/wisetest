---
kind: testcase_skill
config_version: 1
execution_config:
  version: 1
  category: ui
  priority: 200
  match:
    modules: []
    keywords: [UI, 页面, 前端, 表单, 按钮, 弹窗, 抽屉, 组件, 浏览器, 交互]
    scene_types: [general, ui]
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
    - check_id: ui_interaction
      required: true
      apply_when: always
      params: {}
    - check_id: ui_feedback
      required: true
      apply_when: always
      params: {}
  retrieval:
    enabled: true
    top_k: 10
    query_suffixes: [页面交互, 表单校验, 加载状态, 空状态, 错误反馈, 响应式布局]
---

# UI 测试技能

本技能用于 Web 页面和组件交互场景。

## 检查重点

- 验证核心元素、操作入口和业务数据的可见性与可用性。
- 表单覆盖必填、格式、长度、前端反馈和服务端错误回显。
- 操作期间明确检查加载、禁用、防重复提交、成功和失败反馈。
- 覆盖空状态、错误状态、无权限状态以及刷新、前进和后退行为。
- 在关键目标视口验证布局稳定性、内容可读性和核心操作可完成性。

视觉表现描述必须对应可观察结果，不使用“页面显示正常”作为独立预期。
