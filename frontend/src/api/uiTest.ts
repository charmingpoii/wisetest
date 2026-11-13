import request from './request';

export interface UICheckpoint {
  id: number;
  name: string;
  step_index: number;
  assertion_type: string;
  expected?: string;
  semantic_prompt?: string;
  enabled: boolean;
}

export interface UIBaseline {
  id: number;
  checkpoint_id: number;
  status: string;
  viewport: Record<string, number>;
  locale: string;
  timezone: string;
  artifact_path?: string;
  sha256?: string;
}

export interface UIVersion {
  id: number;
  case_id: number;
  version_number: number;
  status: string;
  manifest: Record<string, any>;
  source_code: string;
  validation_results: Record<string, any>;
  generator?: string;
  model?: string;
  checkpoints: UICheckpoint[];
  baselines: UIBaseline[];
  created_at: string;
  updated_at: string;
}

export interface UICase {
  id: number;
  scenario_id: number;
  title: string;
  description?: string;
  ordinal: number;
  scenario_revision: number;
  status: string;
  approved_version_id?: number;
  versions: UIVersion[];
}

export interface UIScenario {
  id: number;
  name: string;
  url: string;
  scenario_description: string;
  status: string;
  revision: number;
  environment: Record<string, any>;
  has_credentials: boolean;
  recipients: string[];
  cases: UICase[];
  archived_by?: number;
  archived_at?: string;
  created_at: string;
  updated_at: string;
}

export interface UIExecutionTask {
  id: number;
  scenario_id?: number;
  schedule_id?: number;
  script_version_id?: number;
  environment_profile_id?: number;
  name: string;
  case_version_ids: number[];
  status: string;
  trigger: string;
  aggregate: Record<string, number>;
  report_path?: string;
  report_url?: string;
  notification_status: string;
  notify?: boolean;
  recipients?: string[];
  case_runs: Array<{ id: number; case_version_id?: number; status: string; duration_ms: number; result: Record<string, any> }>;
  started_at?: string;
  finished_at?: string;
  created_at: string;
  updated_at: string;
}

export interface UISchedule {
  id: number;
  scenario_id?: number;
  script_version_id?: number;
  environment_profile_id?: number;
  environment_profile_revision?: number;
  name: string;
  case_version_ids: number[];
  schedule: string;
  interval_seconds?: number;
  timezone: string;
  recipients: string[];
  enabled: boolean;
  next_run_at?: string;
  archived_by?: number;
  archived_at?: string;
  last_task?: {
    id: number;
    name: string;
    status: string;
    notification_status: string;
    created_at: string;
    finished_at?: string;
  };
}

export const createScenario = (payload: { name: string; url: string; scenario_description: string; recipients: string[]; auth_username?: string | null; auth_password?: string | null }) =>
  request.post<UIScenario>('/ui-test/scenarios', payload);

export interface UIScenarioUpdate {
  name?: string;
  url?: string;
  scenario_description?: string;
  recipients?: string[];
  auth_username?: string;
  auth_password?: string;
  clear_credentials?: boolean;
}

export const listScenarios = (includeArchived = false) =>
  request.get<{ total: number; items: UIScenario[] }>('/ui-test/scenarios', { params: { include_archived: includeArchived } });
export const getScenario = (id: number) => request.get<UIScenario>(`/ui-test/scenarios/${id}`);
export const updateScenario = (id: number, payload: UIScenarioUpdate) =>
  request.patch<UIScenario>(`/ui-test/scenarios/${id}`, payload);
export const archiveScenario = (id: number) => request.delete<UIScenario>(`/ui-test/scenarios/${id}`);
export type UIAgentGenerator = 'builtin' | 'codex' | 'deepseek' | 'openai_compatible';
export const generateScenario = (id: number, generator: UIAgentGenerator = 'deepseek') =>
  request.post<{ job_id: number; scenario_id: number }>(`/ui-test/scenarios/${id}/generations`, { generator });
export const approveVersion = (caseId: number, versionId: number, decision: 'approved' | 'rejected' = 'approved') =>
  request.post<UIVersion>(`/ui-test/cases/${caseId}/versions/${versionId}/approve`, { decision });
export const updateUIVersion = (caseId: number, versionId: number, manifest: Record<string, any>) =>
  request.patch<UIVersion>(`/ui-test/cases/${caseId}/versions/${versionId}`, { manifest });
export const batchApproveVersions = (scenarioId: number, caseVersionIds: number[]) =>
  request.post<{ approved: number[] }>(`/ui-test/scenarios/${scenarioId}/approve`, { case_version_ids: caseVersionIds });
export const approveBaseline = (caseId: number, versionId: number, checkpointId: number) =>
  request.post<UIBaseline>(`/ui-test/cases/${caseId}/versions/${versionId}/baselines/${checkpointId}/approve`, { decision: 'approved' });
export const approveBaselineCandidate = (taskId: number, caseRunId: number, checkpointId: number) =>
  request.post<UIBaseline>(`/ui-test/execution-tasks/${taskId}/case-runs/${caseRunId}/baselines/${checkpointId}/approve`);
export const createExecutionTask = (payload: { scenario_id: number; name: string; case_version_ids: number[]; recipients?: string[]; notify: boolean }) =>
  request.post<UIExecutionTask>('/ui-test/execution-tasks', payload);
export const getExecutionTask = (id: number) => request.get<UIExecutionTask>(`/ui-test/execution-tasks/${id}`);
export const listUIExecutionTasks = () => request.get<{ total: number; items: UIExecutionTask[] }>('/ui-test/execution-tasks');
export const getUIArtifact = (path: string): Promise<Blob> =>
  request.get(path.replace(/^\/api/, ''), { responseType: 'blob' });
export const createUISchedule = (payload: { scenario_id: number; name: string; case_version_ids: number[]; schedule: string; timezone: string; recipients: string[] }) =>
  request.post<UISchedule>('/ui-test/schedules', payload);
export interface UIScheduleUpdate {
  name?: string;
  schedule?: string;
  timezone?: string;
  recipients?: string[];
  enabled?: boolean;
}

export const listUISchedules = (includeArchived = false) =>
  request.get<{ total: number; items: UISchedule[] }>('/ui-test/schedules', { params: { include_archived: includeArchived } });
export const updateUISchedule = (id: number, payload: UIScheduleUpdate) =>
  request.patch<UISchedule>(`/ui-test/schedules/${id}`, payload);
export const toggleUISchedule = (id: number, enabled: boolean) =>
  updateUISchedule(id, { enabled });
export const archiveUISchedule = (id: number) => request.delete<UISchedule>(`/ui-test/schedules/${id}`);
export const runUIScheduleNow = (id: number) => request.post<UIExecutionTask & { job_id: number }>(`/ui-test/schedules/${id}/run`);

export interface UIScriptVersion {
  id: number;
  asset_id: number;
  version_number: number;
  source_type: 'single_spec' | 'playwright_project';
  execution_mode: 'standard' | 'pre_submit';
  status: string;
  entrypoint: string;
  config_path?: string;
  source_hash: string;
  dependency_lock_hash?: string;
  validation_results: Record<string, any>;
  file_manifest: Array<{ path: string; size: number; sha256: string }>;
  created_at: string;
}

export interface UIScriptAsset {
  id: number;
  name: string;
  description?: string;
  source_type: string;
  status: string;
  approved_version_id?: number;
  archived_at?: string;
  versions: UIScriptVersion[];
}

export interface UIEnvironmentProfile {
  id: number;
  name: string;
  description?: string;
  variables: Record<string, string>;
  secret_names: string[];
  allowed_hosts: string[];
  revision: number;
  archived_at?: string;
}

export interface UIScriptTask {
  id: number;
  name: string;
  status: string;
  script_version_id: number;
  environment_profile_id: number;
  aggregate: Record<string, number>;
  report_url?: string;
  notification_status: string;
  started_at?: string;
  finished_at?: string;
  created_at: string;
  run?: {
    status: string;
    attempts: number;
    duration_ms: number;
    error_category?: string;
    result: Record<string, any>;
  };
}

export interface UIScriptAIChangeProposal {
  explanation: string;
  changes: Array<{ path: string; content: string | null; reason: string }>;
  expected_source_hash: string;
  validation: Record<string, any>;
  memories_used: number[];
}

export interface UIAutomationMemory {
  id: number;
  automation_type: string;
  scope: 'project' | 'team';
  resource_type: string;
  resource_id: number;
  source_version_id: number;
  source_execution_id: number;
  problem: string;
  strategy: string;
  verification: Record<string, any>;
  vector_status: string;
  published_at?: string;
  created_at: string;
}

export const listUIScriptAssets = () =>
  request.get<{ total: number; items: UIScriptAsset[] }>('/ui-test/script-assets');

export const listUIEnvironments = () =>
  request.get<{ items: UIEnvironmentProfile[] }>('/ui-test/environments');

export const createUIEnvironment = (payload: { name: string; description?: string; variables: Record<string, string>; secrets: Record<string, string>; allowed_hosts: string[] }) =>
  request.post<UIEnvironmentProfile>('/ui-test/environments', payload);

export const updateUIEnvironment = (profileId: number, payload: { name: string; description?: string; variables: Record<string, string>; secrets: Record<string, string>; allowed_hosts: string[] }) =>
  request.put<UIEnvironmentProfile>(`/ui-test/environments/${profileId}`, payload);

export const importUIScriptAsset = (payload: {
  file: File;
  name: string;
  entrypoint?: string;
  config_path?: string;
  execution_mode?: 'standard' | 'pre_submit';
  asset_id?: number;
}) => {
  const formData = new FormData();
  formData.append('file', payload.file);
  formData.append('name', payload.name);
  if (payload.entrypoint) formData.append('entrypoint', payload.entrypoint);
  if (payload.config_path) formData.append('config_path', payload.config_path);
  if (payload.execution_mode) formData.append('execution_mode', payload.execution_mode);
  if (payload.asset_id) formData.append('asset_id', String(payload.asset_id));
  return request.post<UIScriptAsset>('/ui-test/script-assets/import', formData);
};

export const buildUIScriptVersion = (assetId: number, versionId: number) =>
  request.post<{ job_id: number; version_id: number; status: string }>(`/ui-test/script-assets/${assetId}/versions/${versionId}/build`);

export const approveUIScriptVersion = (assetId: number, versionId: number, decision: 'approved' | 'rejected' = 'approved') =>
  request.post<UIScriptVersion>(`/ui-test/script-assets/${assetId}/versions/${versionId}/approval`, { decision });

export const runUIScriptVersion = (assetId: number, versionId: number, payload: { environment_profile_id: number; timeout_seconds: number; retries: number; notify?: boolean; recipients?: string[] }) =>
  request.post<UIScriptTask & { job_id: number }>(`/ui-test/script-assets/${assetId}/versions/${versionId}/execution-tasks`, payload);

export const getUIScriptTask = (assetId: number, taskId: number) =>
  request.get<UIScriptTask>(`/ui-test/script-assets/${assetId}/execution-tasks/${taskId}`);

export const listUIScriptTasks = (assetId: number) =>
  request.get<{ items: UIScriptTask[] }>(`/ui-test/script-assets/${assetId}/execution-tasks`);

export const createUIScriptSchedule = (assetId: number, versionId: number, payload: { name: string; environment_profile_id: number; timeout_seconds: number; retries: number; schedule: string; timezone: string; enabled: boolean; recipients: string[] }) =>
  request.post<UISchedule>(`/ui-test/script-assets/${assetId}/versions/${versionId}/schedules`, payload);

export const getUIScriptFile = (assetId: number, versionId: number, path: string) =>
  request.get<{ path: string; source: string }>(`/ui-test/script-assets/${assetId}/versions/${versionId}/files`, { params: { path } });

export const applyUIScriptChangeset = (
  assetId: number,
  versionId: number,
  payload: { expected_source_hash: string; description?: string; changes: Array<{ path: string; content: string | null }> },
) => request.post<UIScriptAsset>(`/ui-test/script-assets/${assetId}/versions/${versionId}/changesets`, payload);

export const proposeUIScriptAIChanges = (assetId: number, versionId: number, prompt: string) =>
  request.post<UIScriptAIChangeProposal>(`/ui-test/script-assets/${assetId}/versions/${versionId}/ai-changes`, { prompt });

export const listUIScriptMemories = (assetId: number, query = '') =>
  request.get<{ items: UIAutomationMemory[] }>(`/ui-test/script-assets/${assetId}/memories`, { params: { query } });

export const saveUIScriptMemory = (assetId: number, taskId: number, payload: { problem: string; strategy: string }) =>
  request.post<UIAutomationMemory>(`/ui-test/script-assets/${assetId}/execution-tasks/${taskId}/memory`, payload);

export const publishUIScriptMemory = (assetId: number, memoryId: number) =>
  request.post<UIAutomationMemory>(`/ui-test/script-assets/${assetId}/memories/${memoryId}/publish`);
