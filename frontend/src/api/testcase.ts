import type { AxiosProgressEvent } from 'axios';
import request from './request';

export type AgentName =
  | 'parser'
  | 'planner'
  | 'retriever'
  | 'generator'
  | 'reviewer'
  | 'formatter'
  | 'orchestrator';

export interface AgentLog {
  timestamp?: string;
  agent: AgentName | string;
  scene_index?: number | null;
  event: string;
  message?: string;
  meta?: Record<string, unknown> | null;
}

export interface ConditionFact {
  predicate: string;
  matched: boolean;
  matched_by: string;
  evidence: string;
}

export interface PlanConstraint {
  item_type: 'coverage' | 'methodology' | 'skill' | string;
  item_id: string;
  required: boolean;
  priority: number;
  source_type: 'rule' | 'skill' | string;
  source_id?: string | null;
  apply_when: string;
  params?: Record<string, unknown>;
  matched: boolean;
  matched_by: string;
  evidence: string;
}

export interface ScenePlanSummary {
  scene_index: number;
  base_count?: number | null;
  target_count?: number | null;
  max_count?: number | null;
  constraints?: PlanConstraint[];
  condition_facts?: ConditionFact[];
  retrieval_plan?: {
    enabled: boolean;
    top_k?: number | null;
    query_terms?: string[];
  };
  diagnostics?: string[];
}

export interface CoverageCheck {
  item_type: string;
  item_id: string;
  covered: boolean;
  evidence_case_indices?: number[];
  reason?: string | null;
}

export interface ReviewSummary {
  scene_index: number;
  passed: boolean;
  methodology_checks?: CoverageCheck[];
  coverage_checks?: CoverageCheck[];
  skill_checks?: CoverageCheck[];
  missing_required_items?: string[];
  replace_case_indices?: number[];
  additional_count?: number;
  suggestions?: string | null;
}

export interface GenerationRun {
  run_id: number;
  outline_id: number;
  status: string;
  current_agent?: AgentName | null;
  progress?: {
    total_scenes?: number;
    processed_scenes?: number;
    review_round?: number;
  };
  generated_count?: number;
  logs?: AgentLog[];
  plan_summary?: Record<string, ScenePlanSummary> | null;
  review_summary?: Record<string, ReviewSummary> | null;
  error_message?: string | null;
  effective_config?: Record<string, unknown> | null;
  scene_skill_snapshots?: Record<string, unknown> | null;
  count_diagnostics?: Record<string, unknown> | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export type SkillBindingScope = 'global' | 'auto' | 'manual';
export interface ConfirmedOutlineScene {
  scene: string;
  requirement?: string | null;
  module?: string | null;
  iteration_version?: string | null;
}
export type CountOverride =
  | { mode: 'adaptive' | 'one_per_scene' }
  | { mode: 'fixed_per_scene'; per_scene: number }
  | { mode: 'fixed_total'; total: number };
export interface SkillBinding {
  skill_id: number;
  scope: SkillBindingScope;
  scene_indices: number[];
}

export const createOutlineAgentic = (
  data: {
    title: string;
    file?: File | null;
    supplement?: string;
    categoryIds?: number[];
    ruleTemplateId?: number | null;
    skillIds?: number[];
    skillBindings?: SkillBinding[];
    draftFirst?: boolean;
    modelConnectionId?: number | null;
  },
  onProgress?: (percent: number) => void
) => {
  const formData = new FormData();
  formData.append('title', data.title);
  if (data.file) formData.append('file', data.file);
  if (data.supplement) formData.append('supplement', data.supplement);
  if (data.categoryIds && data.categoryIds.length > 0) {
    formData.append('category_ids', JSON.stringify(data.categoryIds));
  }
  if (data.ruleTemplateId != null) {
    formData.append('rule_template_id', String(data.ruleTemplateId));
  }
  if (data.skillIds && data.skillIds.length > 0) {
    formData.append('skill_ids', JSON.stringify(data.skillIds));
  }
  if (data.skillBindings) formData.append('skill_bindings', JSON.stringify(data.skillBindings));
  if (data.draftFirst) formData.append('draft_first', 'true');
  if (data.modelConnectionId != null) formData.append('model_connection_id', String(data.modelConnectionId));
  return request.post('/testcases/outlines/create-agentic', formData, {
    onUploadProgress: (e: AxiosProgressEvent) => {
      if (e.total && onProgress) {
        onProgress(Math.round((e.loaded * 100) / e.total));
      }
    },
  });
};

export const startAgenticGeneration = (
  outlineId: number,
  params?: {
    ruleTemplateId?: number | null;
    skillIds?: number[];
    skillBindings?: SkillBinding[];
    countOverride?: CountOverride;
    maxReviewRounds?: number;
    modelConnectionId?: number | null;
    enablePlanner?: boolean;
    enableReviewer?: boolean;
  }
) => {
  const formData = new FormData();
  if (params?.modelConnectionId != null) formData.append('model_connection_id', String(params.modelConnectionId));
  if (params?.ruleTemplateId != null) {
    formData.append('rule_template_id', String(params.ruleTemplateId));
  }
  if (params?.skillIds && params.skillIds.length > 0) {
    formData.append('skill_ids', JSON.stringify(params.skillIds));
  }
  if (params?.skillBindings) formData.append('skill_bindings', JSON.stringify(params.skillBindings));
  if (params?.countOverride) formData.append('count_override', JSON.stringify(params.countOverride));
  if (params?.maxReviewRounds != null) {
    formData.append('max_review_rounds', String(params.maxReviewRounds));
  }
  if (params?.enablePlanner != null) {
    formData.append('enable_planner', String(params.enablePlanner));
  }
  if (params?.enableReviewer != null) {
    formData.append('enable_reviewer', String(params.enableReviewer));
  }
  return request.post(`/testcases/outlines/${outlineId}/generate-agentic`, formData);
};

export const getGenerationRun = (runId: number) =>
  request.get<GenerationRun>(`/testcases/generation-runs/${runId}`);

export const cancelGenerationRun = (runId: number) =>
  request.post(`/testcases/generation-runs/${runId}/cancel`);

export const createOutline = (
  data: {
    title: string;
    file?: File | null;
    supplement?: string;
    categoryIds?: number[];
    ruleTemplateId?: number | null;
    skillIds?: number[];
  },
  onProgress?: (percent: number) => void
) => {
  const formData = new FormData();
  formData.append('title', data.title);
  if (data.file) formData.append('file', data.file);
  if (data.supplement) formData.append('supplement', data.supplement);
  if (data.categoryIds && data.categoryIds.length > 0) {
    formData.append('category_ids', JSON.stringify(data.categoryIds));
  }
  if (data.ruleTemplateId != null) {
    formData.append('rule_template_id', String(data.ruleTemplateId));
  }
  if (data.skillIds && data.skillIds.length > 0) {
    formData.append('skill_ids', JSON.stringify(data.skillIds));
  }
  return request.post('/testcases/outlines/create', formData, {
    onUploadProgress: (e: AxiosProgressEvent) => {
      if (e.total && onProgress) {
        onProgress(Math.round((e.loaded * 100) / e.total));
      }
    },
  });
};

// 保留旧接口以兼容已有代码
export const uploadOutline = (file: File, onProgress?: (percent: number) => void) => {
  const formData = new FormData();
  formData.append('file', file);
  return request.post('/testcases/outlines/upload', formData, {
    onUploadProgress: (e: AxiosProgressEvent) => {
      if (e.total && onProgress) {
        onProgress(Math.round((e.loaded * 100) / e.total));
      }
    },
  });
};

export const getOutlines = (params?: any) =>
  request.get('/testcases/outlines', { params });

export const getOutlineDetail = (id: number) =>
  request.get(`/testcases/outlines/${id}`);

export const confirmOutlineDraft = (id: number, revision: number, scenes: ConfirmedOutlineScene[]) =>
  request.put(`/testcases/outlines/${id}/confirm`, { revision, scenes });

export const retryOutlineDraft = (id: number, modelConnectionId: number | null) => {
  const form = new FormData();
  if (modelConnectionId != null) form.append('model_connection_id', String(modelConnectionId));
  return request.post(`/testcases/outlines/${id}/retry-draft`, form);
};

export const deleteOutline = (id: number) =>
  request.delete(`/testcases/outlines/${id}`);

export const regenerateOutline = (id: number, ruleTemplateId?: number | null, skillIds?: number[]) => {
  const formData = new FormData();
  if (ruleTemplateId != null) formData.append('rule_template_id', String(ruleTemplateId));
  if (skillIds && skillIds.length > 0) {
    formData.append('skill_ids', JSON.stringify(skillIds));
  }
  return request.post(`/testcases/outlines/${id}/regenerate`, formData);
};

export const previewOutline = (id: number, limit?: number, offset?: number) =>
  request.get(`/testcases/outlines/${id}/preview`, { params: { limit, offset } });

export const downloadOutline = (id: number) =>
  request.get(`/testcases/outlines/${id}/download`, {
    responseType: 'blob',
  });

// 测试用例审批与匹配
export const getOutlineScenes = (outlineId: number) =>
  request.get(`/testcases/outlines/${outlineId}/scenes`);

export const getOutlineTestCases = (outlineId: number, params?: {
  scene_index?: number;
  match_status?: string;
  approval_status?: string;
  skip?: number;
  limit?: number;
}) =>
  request.get(`/testcases/outlines/${outlineId}/test-cases`, { params });

export const matchTestCase = (caseId: number, sceneIndex: number) => {
  const formData = new FormData();
  formData.append('scene_index', String(sceneIndex));
  return request.post(`/testcases/test-cases/${caseId}/match`, formData);
};

export const approveTestCase = (caseId: number, approvalStatus: 'approved' | 'rejected') => {
  const formData = new FormData();
  formData.append('approval_status', approvalStatus);
  return request.post(`/testcases/test-cases/${caseId}/approve`, formData);
};

export const batchApproveTestCases = (outlineId: number, caseIds: number[], approvalStatus: 'approved' | 'rejected') => {
  const formData = new FormData();
  formData.append('case_ids', JSON.stringify(caseIds));
  formData.append('approval_status', approvalStatus);
  return request.post(`/testcases/outlines/${outlineId}/batch-approve`, formData);
};

export const finishOutlineReview = (outlineId: number, approvalStatus: 'approved' | 'rejected') => {
  const formData = new FormData();
  formData.append('approval_status', approvalStatus);
  return request.post(`/testcases/outlines/${outlineId}/finish-review`, formData);
};

// 按指令重新生成单条用例（就地更新）
export const regenerateTestCase = (caseId: number, instruction: string, modelConnectionId?: number | null) => {
  const formData = new FormData();
  formData.append('instruction', instruction);
  if (modelConnectionId != null) formData.append('model_connection_id', String(modelConnectionId));
  return request.post(`/testcases/test-cases/${caseId}/regenerate`, formData);
};

// 按指令对某个测试点（场景）重新生成用例（替换该测试点下全部用例）
export const regenerateScene = (outlineId: number, sceneIndex: number, instruction: string, modelConnectionId?: number | null) => {
  const formData = new FormData();
  formData.append('instruction', instruction);
  if (modelConnectionId != null) formData.append('model_connection_id', String(modelConnectionId));
  return request.post(`/testcases/outlines/${outlineId}/scenes/${sceneIndex}/regenerate`, formData);
};
