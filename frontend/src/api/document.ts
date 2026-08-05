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

export interface DocumentChunk {
  chunk_key: string;
  document_id: number;
  ordinal: number;
  page_number?: number;
  source_start?: number;
  source_end?: number;
  content: string;
  content_hash: string;
  hit_count: number;
  meta_info?: Record<string, any>;
}

export const createDocumentPreviewSession = (id: number) =>
  request.post<{ token: string; expires_at: string; file_url: string }>(`/documents/${id}/preview-session`);

export const getDocumentPreviewFile = (id: number, token: string): Promise<Blob> =>
  request.get(`/documents/${id}/preview/file`, { params: { token }, responseType: 'blob' });

export const requestDocumentPreviewConversion = (id: number, force = false) =>
  request.post<{ status: string }>(`/documents/${id}/preview/convert`, undefined, { params: { force } });

export const createDocumentPreviewArtifactSession = (id: number) =>
  request.post<{ token: string; expires_at: string; file_url: string }>(`/documents/${id}/preview/artifact-session`);

export const getDocumentPreviewArtifact = (id: number, token: string): Promise<Blob> =>
  request.get(`/documents/${id}/preview/artifact`, { params: { token }, responseType: 'blob' });

export const getDocumentChunks = (id: number, params?: {
  skip?: number;
  limit?: number;
  q?: string;
  page_number?: number;
}) => request.get<{ total: number; items: DocumentChunk[] }>(`/documents/${id}/chunks`, { params });

export const getDocumentChunkContext = (id: number, chunkKey: string) =>
  request.get(`/documents/${id}/chunks/${encodeURIComponent(chunkKey)}/context`);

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
