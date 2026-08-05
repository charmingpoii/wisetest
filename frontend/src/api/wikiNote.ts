import request from './request';

export interface WikiAnchor {
  block_id?: string;
  exact_quote?: string;
  prefix?: string;
  suffix?: string;
  start_offset?: number;
  end_offset?: number;
}

export interface WikiNote {
  id: number;
  page_id?: number;
  document_id?: number;
  user_id: number;
  author: { username?: string; full_name?: string };
  note_type: 'page' | 'highlight' | 'comment';
  content: string;
  visibility: 'private' | 'public';
  color?: string;
  tags: string[];
  anchor?: WikiAnchor;
  anchor_status: 'attached' | 'relocated' | 'orphaned';
  index_status: string;
  updated_at?: string;
}

export const getWikiNotes = (pageId: number) =>
  request.get<{ total: number; items: WikiNote[] }>('/wiki/notes', { params: { page_id: pageId } });

export const createWikiNote = (data: {
  page_id: number;
  note_type: WikiNote['note_type'];
  content?: string;
  visibility?: WikiNote['visibility'];
  color?: string;
  tags?: string[];
  anchor?: WikiAnchor;
}) => request.post<WikiNote>('/wiki/notes', data);

export const updateWikiNote = (id: number, data: Partial<Pick<WikiNote, 'content' | 'visibility' | 'color' | 'tags' | 'anchor'>>) =>
  request.patch<WikiNote>(`/wiki/notes/${id}`, data);

export const deleteWikiNote = (id: number) => request.delete(`/wiki/notes/${id}`);

export const rebindWikiNote = (id: number, anchor: WikiAnchor) =>
  request.post<WikiNote>(`/wiki/notes/${id}/rebind`, { anchor });

export const getDocumentNotes = (documentId: number) =>
  request.get<{ total: number; items: WikiNote[] }>(`/documents/${documentId}/notes`);

export const createDocumentNote = (documentId: number, data: {
  note_type: WikiNote['note_type'];
  content?: string;
  visibility?: WikiNote['visibility'];
  color?: string;
  tags?: string[];
  anchor?: WikiAnchor;
}) => request.post<WikiNote>(`/documents/${documentId}/notes`, data);

export const updateDocumentNote = (documentId: number, id: number, data: Partial<Pick<WikiNote, 'content' | 'visibility' | 'color' | 'tags' | 'anchor'>>) =>
  request.patch<WikiNote>(`/documents/${documentId}/notes/${id}`, data);

export const deleteDocumentNote = (documentId: number, id: number) =>
  request.delete(`/documents/${documentId}/notes/${id}`);

export const rebindDocumentNote = (documentId: number, id: number, anchor: WikiAnchor) =>
  request.post<WikiNote>(`/documents/${documentId}/notes/${id}/rebind`, { anchor });
