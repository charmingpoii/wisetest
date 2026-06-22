import request from './request';

export const searchKnowledge = (data: { query: string; top_k?: number }) =>
  request.post('/rag/search', data);

export const chat = (data: { message: string; session_id?: string }) =>
  request.post('/rag/chat', data);

export const getChatHistory = (params?: { session_id?: string; limit?: number }) =>
  request.get('/rag/chat/history', { params });

export const deleteChatHistory = (session_id: string) =>
  request.delete(`/rag/chat/history/${session_id}`);
