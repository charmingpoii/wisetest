import request from './request';

export const getSkills = (params?: { category?: string; include_inactive?: boolean; skip?: number; limit?: number }) =>
  request.get('/skills', { params });

export const getSkillDetail = (id: number) =>
  request.get(`/skills/${id}`);

export const createSkill = (data: {
  name: string;
  description?: string;
  category: string;
  content: string;
}) => {
  const formData = new FormData();
  formData.append('name', data.name);
  formData.append('category', data.category);
  formData.append('content', data.content);
  if (data.description) formData.append('description', data.description);
  return request.post('/skills', formData);
};

export const updateSkill = (id: number, data: {
  name?: string;
  description?: string;
  category?: string;
  content?: string;
  is_active?: boolean;
}) => {
  const formData = new FormData();
  if (data.name !== undefined) formData.append('name', data.name);
  if (data.description !== undefined) formData.append('description', data.description);
  if (data.category !== undefined) formData.append('category', data.category);
  if (data.content !== undefined) formData.append('content', data.content);
  if (data.is_active !== undefined) formData.append('is_active', String(data.is_active));
  return request.put(`/skills/${id}`, formData);
};

export const deleteSkill = (id: number) =>
  request.delete(`/skills/${id}`);
