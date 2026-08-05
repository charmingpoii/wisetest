---
kind: testcase_skill
config_version: 1
execution_config:
  version: 1
  category: security
  priority: 300
  match:
    modules: []
    keywords: [权限, 角色, 鉴权, 登录, Token, 越权, 数据隔离, 敏感操作, 安全]
    scene_types: [general, security]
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
    - check_id: authentication
      required: true
      apply_when: always
      params: {}
    - check_id: access_control
      required: true
      apply_when: has_auth_or_roles
      params: {}
  retrieval:
    enabled: true
    top_k: 12
    query_suffixes: [认证策略, 角色权限, 水平越权, 垂直越权, 数据隔离, 敏感操作]
---

# 权限安全测试技能

本技能用于身份认证、角色授权、数据隔离和敏感操作场景。

## 检查重点

- 覆盖未登录、凭证缺失、过期、撤销和错误凭证。
- 验证普通用户访问管理资源、用户间数据访问等水平与垂直越权。
- 角色或权限变化后，验证当前会话、缓存权限和后续请求的生效行为。
- 对删除、导出和配置变更等敏感操作验证额外授权、确认和审计。
- 列表、详情、搜索、导出和直接对象引用必须保持一致的数据隔离。

安全检查应使用明确的角色、资源所有者和预期拒绝方式，不以笼统的“无权限”代替可判定结果。
