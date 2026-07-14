import request from './request';

export const getDocuments = (params?: any) =>
  request.get('/documents', { params });

export const uploadDocument = (file: File, categoryId?: number, onProgress?: (percent: number) => void) => {
  const formData = new FormData();
  formData.append('file', file);
  if (categoryId !== undefined && categoryId !== null) {
    formData.append('category_id', String(categoryId));
  }
  return request.post('/documents/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (e: any) => {
      if (e.total && onProgress) {
        onProgress(Math.round((e.loaded * 100) / e.total));
      }
    },
  });
};

export const deleteDocument = (id: number) =>
  request.delete(`/documents/${id}`);

export const reindexDocument = (id: number) =>
  request.post(`/documents/${id}/reindex`);

export const getDocumentWiki = (id: number) =>
  request.get(`/documents/${id}/wiki`);

export const convertDocumentWiki = (id: number) =>
  request.post(`/documents/${id}/wiki/convert`);

export const updateDocumentCategory = (id: number, categoryId: number | null) =>
  request.put(`/documents/${id}/category`, { category_id: categoryId });

export const getDocumentPreview = (id: number) =>
  request.get(`/documents/${id}/preview`);

export const getDocumentPreviewFile = (id: number): Promise<Blob> =>
  request.get(`/documents/${id}/preview/file`, { responseType: 'blob' });

export const getCategoryTree = () =>
  request.get('/documents/categories/tree');

export const getCategoryList = () =>
  request.get('/documents/categories/list');

export const createCategory = (data: { name: string; parent_id?: number | null; sort_order?: number }) =>
  request.post('/documents/categories', data);

export const updateCategory = (id: number, data: { name?: string; parent_id?: number | null; sort_order?: number }) =>
  request.put(`/documents/categories/${id}`, data);

export const deleteCategory = (id: number) =>
  request.delete(`/documents/categories/${id}`);
