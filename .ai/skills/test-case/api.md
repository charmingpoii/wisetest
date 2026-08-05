---
kind: testcase_skill
config_version: 1
execution_config:
  version: 1
  category: api
  priority: 200
  match:
    modules: []
    keywords: [API, 接口, HTTP, REST, GraphQL, RPC, endpoint, 状态码]
    scene_types: [general, api]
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
    - check_id: http_contract
      required: true
      apply_when: always
      params: {}
    - check_id: authentication
      required: true
      apply_when: has_auth_or_roles
      params: {}
    - check_id: parameter_validation
      required: true
      apply_when: has_classifiable_input
      params: {}
    - check_id: idempotency
      required: true
      apply_when: always
      params: {}
    - check_id: response_structure
      required: true
      apply_when: always
      params: {}
  retrieval:
    enabled: true
    top_k: 12
    query_suffixes: [接口契约, HTTP方法, 状态码, 鉴权, 参数校验, 幂等性, 响应结构]
---

# 接口测试技能

本技能用于 REST、GraphQL、RPC 等接口场景，可自动匹配，也可手动绑定到明确的接口测试点。

## 检查重点

- 验证 HTTP 方法、路径、状态码和请求响应契约。
- 存在鉴权时覆盖缺失、失效、错误凭证和越权角色。
- 对必填、类型、格式、长度和业务约束执行参数校验。
- 对写操作验证重复请求、超时重试和幂等键行为。
- 响应字段的存在性、类型、空值语义和错误结构必须与契约一致。

通用检查项与接口专项检查项应在同一数量预算内组合覆盖。
