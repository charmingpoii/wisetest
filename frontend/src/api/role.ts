import request from './request';

export const getRoles = (params?: any) =>
  request.get('/roles', { params });

export const createRole = (data: any) =>
  request.post('/roles', data);

export const updateRole = (id: number, data: any) =>
  request.put(`/roles/${id}`, data);

export const deleteRole = (id: number) =>
  request.delete(`/roles/${id}`);

export const getRole = (id: number) =>
  request.get(`/roles/${id}`);

export const assignRolePermissions = (id: number, data: { permission_ids: number[] }) =>
  request.post(`/roles/${id}/permissions`, data);

export const getPermissions = () =>
  request.get('/roles/permissions/list');

export const getMenuTree = () =>
  request.get('/roles/menus/tree');

export const createMenu = (data: any) =>
  request.post('/roles/menus', data);

export const updateMenu = (id: number, data: any) =>
  request.put(`/roles/menus/${id}`, data);

export const deleteMenu = (id: number) =>
  request.delete(`/roles/menus/${id}`);
