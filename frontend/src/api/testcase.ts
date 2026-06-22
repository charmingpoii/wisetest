import request from './request';

export const createOutline = (
  data: {
    title: string;
    file?: File | null;
    supplement?: string;
    categoryIds?: number[];
    ruleTemplateId?: number | null;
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

export const regenerateOutline = (id: number, ruleTemplateId?: number | null) => {
  const formData = new FormData();
  if (ruleTemplateId != null) formData.append('rule_template_id', String(ruleTemplateId));
  return request.post(`/testcases/outlines/${id}/regenerate`, formData);
};

export const previewOutline = (id: number, limit?: number, offset?: number) =>
  request.get(`/testcases/outlines/${id}/preview`, { params: { limit, offset } });

export const downloadOutline = (id: number) =>
  request.get(`/testcases/outlines/${id}/download`, {
    responseType: 'blob',
  });
