import request from './request';

export const listEvalDatasets = (params?: { skip?: number; limit?: number }) =>
  request.get('/evaluation/datasets', { params });

export const createEvalDataset = (data: {
  name: string;
  description?: string;
  document_ids: number[];
  queries: any[];
  version?: string;
}) => request.post('/evaluation/datasets', data);

export const getEvalDataset = (id: number) => request.get(`/evaluation/datasets/${id}`);

export const getEvalDatasetQueries = (id: number) => request.get(`/evaluation/datasets/${id}/queries`);

export const runEval = (
  id: number,
  data: {
    strategies?: string[];
    k_values?: number[];
    include_raw?: boolean;
  }
) => request.post(`/evaluation/datasets/${id}/run`, data);

export const listEvalRuns = (params?: { dataset_id?: number; skip?: number; limit?: number }) =>
  request.get('/evaluation/runs', { params });

export const getEvalRun = (id: number) => request.get(`/evaluation/runs/${id}`);

export const getEvalRunMarkdown = (id: number) => request.get(`/evaluation/runs/${id}/markdown`);
