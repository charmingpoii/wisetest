import request from './request';

export interface AutomationMcpSettings {
  can_check: boolean;
  postman_configured: boolean;
  k6_configured: boolean;
  load_targets: { id: string; name: string }[];
}

export interface HealthSmokeResult {
  passed: boolean;
  output: string;
}

export const getAutomationMcpSettings = () => request.get<AutomationMcpSettings>('/automation-mcp/settings');
export const checkPostmanMcp = () => request.post<{ tool_count: number }>('/automation-mcp/postman/check');
export const runK6HealthSmoke = () => request.post<HealthSmokeResult>('/automation-mcp/k6/health-smoke');

export interface LoadParameters { target_id: string; vus: number; iterations: number; p95_ms: number; error_rate_percent: number }
export interface LoadResult {
  id?: number; created_at?: string; username?: string;
  passed: boolean; target: { id: string; name: string }; parameters: LoadParameters;
  metrics?: { requests: number; completed_iterations: number; p95_ms: number; error_rate: number };
  output?: string; error?: string;
}
export const runK6LoadCheck = (parameters: LoadParameters) => request.post<LoadResult>('/automation-mcp/k6/load-check', parameters, { timeout: 60000 });
export const getK6LoadHistory = () => request.get<{ items: LoadResult[] }>('/automation-mcp/k6/runs');
