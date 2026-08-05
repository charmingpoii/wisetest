import request from './request';

export type EvaluationTarget = 'document' | 'chunk' | 'wiki_page' | 'chat_history';

export interface ContentEvaluation {
  id: number;
  target_type: EvaluationTarget;
  target_key: string;
  user_id: number;
  author: { username?: string; full_name?: string };
  rating?: number;
  vote?: -1 | 1;
  tags: string[];
  comment?: string;
  is_active: boolean;
  negative_status: string;
  created_at?: string;
  updated_at?: string;
}

export interface EvaluationSummary {
  total: number;
  rating_count: number;
  average_rating?: number;
  up_count: number;
  down_count: number;
  tag_counts: Record<string, number>;
}

export const createEvaluation = (data: {
  target_type: EvaluationTarget;
  target_key: string;
  rating?: number;
  vote?: -1 | 1;
  tags?: string[];
  comment?: string;
}) => request.post<ContentEvaluation>('/feedback/evaluations', data);

export const getEvaluations = (params: { target_type: EvaluationTarget; target_key: string }) =>
  request.get<{ total: number; items: ContentEvaluation[] }>('/feedback/evaluations', { params });

export const getEvaluationSummary = (params: { target_type: EvaluationTarget; target_key: string }) =>
  request.get<EvaluationSummary>('/feedback/evaluations/summary', { params });

export const updateEvaluation = (id: number, data: Partial<Pick<ContentEvaluation, 'rating' | 'vote' | 'tags' | 'comment'>>) =>
  request.patch<ContentEvaluation>(`/feedback/evaluations/${id}`, data);

export const revokeEvaluation = (id: number) => request.delete(`/feedback/evaluations/${id}`);
