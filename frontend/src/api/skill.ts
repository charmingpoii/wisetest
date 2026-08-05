import request from './request';

export const getSkills = (params?: { category?: string; purpose?: string; include_inactive?: boolean; scope?: string; skip?: number; limit?: number }) =>
  request.get('/skills', { params });

export const getSkillDetail = (id: number) =>
  request.get(`/skills/${id}`);

export const createSkill = (data: {
  name: string;
  description?: string | null;
  category: string;
  content: string;
  visibility: string;
  purpose?: string;
  executionConfig?: Record<string, unknown>;
}) => {
  const formData = new FormData();
  formData.append('name', data.name);
  formData.append('category', data.category);
  formData.append('content', data.content);
  formData.append('visibility', data.visibility);
  if (data.purpose) formData.append('purpose', data.purpose);
  if (data.executionConfig !== undefined) formData.append('execution_config', JSON.stringify(data.executionConfig));
  formData.append('description', data.description ?? '');
  return request.post('/skills', formData);
};

export const updateSkill = (id: number, data: {
  name?: string;
  description?: string | null;
  category?: string;
  content?: string;
  is_active?: boolean;
  visibility?: string;
  purpose?: string;
  executionConfig?: Record<string, unknown>;
}) => {
  const formData = new FormData();
  if (data.name !== undefined) formData.append('name', data.name);
  if (data.description !== undefined) formData.append('description', data.description ?? '');
  if (data.category !== undefined) formData.append('category', data.category);
  if (data.content !== undefined) formData.append('content', data.content);
  if (data.is_active !== undefined) formData.append('is_active', String(data.is_active));
  if (data.visibility !== undefined) formData.append('visibility', data.visibility);
  if (data.purpose !== undefined) formData.append('purpose', data.purpose);
  if (data.executionConfig !== undefined) formData.append('execution_config', JSON.stringify(data.executionConfig));
  return request.put(`/skills/${id}`, formData);
};

export const deleteSkill = (id: number) =>
  request.delete(`/skills/${id}`);

export const downloadSkillTemplate = (category: 'general' | 'api' | 'ui' | 'security') =>
  request.get(`/skills/samples/${category}`, { responseType: 'blob' });
