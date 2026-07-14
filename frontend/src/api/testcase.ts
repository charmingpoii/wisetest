import request from './request';

export const createOutlineAgentic = (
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
  return request.post('/testcases/outlines/create-agentic', formData, {
    onUploadProgress: (e: any) => {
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
    maxReviewRounds?: number;
    enablePlanner?: boolean;
    enableReviewer?: boolean;
  }
) => {
  const formData = new FormData();
  if (params?.ruleTemplateId != null) {
    formData.append('rule_template_id', String(params.ruleTemplateId));
  }
  if (params?.skillIds && params.skillIds.length > 0) {
    formData.append('skill_ids', JSON.stringify(params.skillIds));
  }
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
  request.get(`/testcases/generation-runs/${runId}`);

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
    onUploadProgress: (e: any) => {
      if (e.total && onProgress) {
        onProgress(Math.round((e.loaded * 100) / e.total));
      }
    },
  });
};

// 保留旧接口以兼容已有代码
export const uploadOutline = (file: File, onProgress?: (percent: number) => void) => {
  console.log('[UPLOAD] file:', file, 'type:', typeof file, 'instanceof File:', file instanceof File, 'size:', file.size, 'name:', file.name);
  const formData = new FormData();
  formData.append('file', file);
  console.log('[UPLOAD] FormData entries:', Array.from((formData as any).entries()).map(([k, v]: any) => ({ key: k, type: typeof v, size: v.size, name: v.name })));
  return request.post('/testcases/outlines/upload', formData, {
    onUploadProgress: (e: any) => {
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
export const regenerateTestCase = (caseId: number, instruction: string) => {
  const formData = new FormData();
  formData.append('instruction', instruction);
  return request.post(`/testcases/test-cases/${caseId}/regenerate`, formData);
};

// 按指令对某个测试点（场景）重新生成用例（替换该测试点下全部用例）
export const regenerateScene = (outlineId: number, sceneIndex: number, instruction: string) => {
  const formData = new FormData();
  formData.append('instruction', instruction);
  return request.post(`/testcases/outlines/${outlineId}/scenes/${sceneIndex}/regenerate`, formData);
};
