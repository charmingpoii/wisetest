import request from './request';

export const getRuleTemplates = (params?: { scope?: string; purpose?: string; skip?: number; limit?: number }) =>
  request.get('/rule-templates', { params });

export const getRuleTemplateDetail = (id: number) =>
  request.get(`/rule-templates/${id}`);

export const createRuleTemplate = (
  data: {
    name: string;
    description?: string | null;
    visibility: string;
    purpose?: string;
    file?: File;
    content?: string;
    executionConfig?: Record<string, unknown>;
  },
  onProgress?: (percent: number) => void
) => {
  const formData = new FormData();
  formData.append('name', data.name);
  formData.append('description', data.description ?? '');
  formData.append('visibility', data.visibility);
  if (data.purpose) formData.append('purpose', data.purpose);
  if (data.file) formData.append('file', data.file);
  if (data.content !== undefined) formData.append('content', data.content);
  if (data.executionConfig !== undefined) formData.append('execution_config', JSON.stringify(data.executionConfig));
  return request.post('/rule-templates', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (e: any) => {
      if (e.total && onProgress) {
        onProgress(Math.round((e.loaded * 100) / e.total));
      }
    },
  });
};

export const updateRuleTemplate = (
  id: number,
  data: {
    name?: string;
    description?: string | null;
    visibility?: string;
    purpose?: string;
    file?: File;
    content?: string;
    executionConfig?: Record<string, unknown>;
  }
) => {
  const formData = new FormData();
  if (data.name !== undefined) formData.append('name', data.name);
  if (data.description !== undefined) formData.append('description', data.description ?? '');
  if (data.visibility !== undefined) formData.append('visibility', data.visibility);
  if (data.purpose !== undefined) formData.append('purpose', data.purpose);
  if (data.file) formData.append('file', data.file);
  if (data.content !== undefined) formData.append('content', data.content);
  if (data.executionConfig !== undefined) formData.append('execution_config', JSON.stringify(data.executionConfig));
  return request.put(`/rule-templates/${id}`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
};

export const deleteRuleTemplate = (id: number) =>
  request.delete(`/rule-templates/${id}`);

export const setDefaultTemplate = (templateId: number | null) =>
  request.post('/rule-templates/set-default', { template_id: templateId });

export const getMyDefaultTemplate = () =>
  request.get('/rule-templates/my/default');
