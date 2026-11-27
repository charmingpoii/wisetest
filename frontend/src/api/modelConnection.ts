import request from './request';

export type ModelProtocol = 'chat_completions' | 'responses';

export interface ProviderHeader {
  name: string;
  value: string;
}

export interface ModelConnection {
  id: number;
  name: string;
  base_url: string;
  model: string;
  protocol: ModelProtocol;
  shared: boolean;
  active: boolean;
  revision: number;
  verified: boolean;
  editable: boolean;
  has_request_headers?: boolean;
}

export interface ModelConnectionResponse {
  default: { id: null; name: string; model: string; available: boolean };
  items: ModelConnection[];
}

export interface ModelConnectionInput {
  name: string;
  base_url: string;
  model: string;
  api_key?: string;
  request_headers?: ProviderHeader[];
  protocol: ModelProtocol;
  shared: boolean;
  active: boolean;
}

export const listModelConnections = () => request.get<ModelConnectionResponse>('/model-connections');
export const createModelConnection = (payload: ModelConnectionInput) => request.post<ModelConnection>('/model-connections', payload);
export const updateModelConnection = (id: number, payload: ModelConnectionInput) => request.put<ModelConnection>('/model-connections/' + id, payload);
export const checkModelConnection = (id: number) => request.post('/model-connections/' + id + '/check', undefined, { timeout: 150000 });
export const discoverProviderModels = (payload: Pick<ModelConnectionInput, 'base_url' | 'api_key' | 'request_headers'> & { connection_id?: number }) =>
  request.post<{ models: string[] }>('/model-connections/discover', payload, { timeout: 25000 });
