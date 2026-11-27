import request from './request';

export type ClientType = 'httpx' | 'requests';
export type AuthType = 'none' | 'bearer' | 'basic' | 'api_key' | 'custom_header';

export interface NormalizedOperation {
  operation_key: string;
  operation_id?: string;
  group: string;
  name: string;
  method: string;
  path: string;
  description?: string;
  parameters: Record<string, unknown>[];
  request_body?: Record<string, unknown>;
  responses: Record<string, unknown>;
  examples: unknown[];
  variables: string[];
  auth: Record<string, unknown>[];
}

export interface ParseWarning {
  code: string;
  message: string;
  operation_key?: string;
  path?: string;
  item?: string;
}

export interface AutoTestProject {
  id: number;
  name: string;
  document_type: 'openapi' | 'postman' | 'pytest';
  source_name: string;
  source_size: number;
  operation_count: number;
  parse_warnings: ParseWarning[];
  auth_schemes: Record<string, unknown>[];
  operations: NormalizedOperation[];
  latest_version_id?: number;
  latest_version_number?: number;
  latest_status?: string;
  latest_validation_status?: string;
  created_at: string;
  updated_at: string;
}

export interface ManifestFile {
  id: string;
  path: string;
  size: number;
  language: string;
  sha256?: string;
}

export interface AiBatchDiagnostic {
  batch: number;
  operation_keys: string[];
  success_mode?: 'structured_json' | 'raw_json_repair' | null;
  attempts: {
    mode: 'structured_json' | 'raw_json_repair';
    latency_ms: number;
    result: 'success' | 'failed';
    error_category?: 'timeout' | 'transport_error' | 'json_parse_error' | 'schema_validation_error' | 'operation_scope_error';
    error_summary?: string;
  }[];
}

export interface GenerationVersion {
  id: number;
  project_id: number;
  version_number: number;
  status: string;
  selected_operation_keys: string[];
  regenerate_operation_keys: string[];
  client_type: ClientType;
  auth_config: Record<string, string>;
  rule_template_id?: number;
  rule_snapshot?: { id: number; name: string; purpose: string };
  skill_ids: number[];
  skill_snapshots: { id: number; name: string; purpose: string; category: string }[];
  supplement?: string;
  base_version_id?: number;
  generation_manifest?: {
    files: ManifestFile[];
    warnings: ParseWarning[];
    ai_diagnostics?: AiBatchDiagnostic[];
    ai_skipped_operation_keys?: string[];
    deduplication?: { removed_scenarios: number };
    validation: ValidationResult;
    selected_operation_keys: string[];
    origin?: 'generated' | 'imported' | 'edited';
    source_hash?: string;
  };
  validation_results?: ValidationResult;
  operation_count: number;
  test_count: number;
  warning_count: number;
  error_message?: string;
  created_at: string;
  updated_at: string;
}

export interface ValidationResult {
  status: 'passed' | 'failed';
  issues: { severity: string; code: string; file?: string; line?: number; message: string; operation_key?: string }[];
  summary: { python_files: number; tests: number; operations: number; covered_operations: number };
}

export interface AutoTestExecution {
  id: number;
  project_id: number;
  version_id: number;
  environment_profile_id: number;
  schedule_id?: number;
  status: string;
  timeout_seconds: number;
  aggregate: { total?: number; passed?: number; failed?: number };
  result: { exit_code?: number; duration?: number; logs?: string };
  error_category?: string;
  started_at?: string;
  finished_at?: string;
  created_at: string;
  job_id?: number;
}

export interface AutoTestSchedule {
  id: number;
  project_id: number;
  version_id: number;
  environment_profile_id: number;
  name: string;
  schedule: string;
  interval_seconds: number;
  timezone: string;
  timeout_seconds: number;
  enabled: boolean;
  next_run_at?: string;
  last_run_at?: string;
  archived_at?: string;
  created_at: string;
  updated_at: string;
  project_name?: string;
  version_number?: number;
  environment_name?: string;
  last_execution?: AutoTestExecution;
}

export interface AutoTestSchedulePayload {
  project_id: number;
  version_id: number;
  environment_profile_id: number;
  name: string;
  schedule: string;
  timezone: string;
  timeout_seconds: number;
  enabled: boolean;
}

export interface AIChangeProposal {
  explanation: string;
  expected_source_hash: string;
  changes: Array<{ path: string; content: string | null; reason: string }>;
  validation: ValidationResult;
  memories_used: number[];
}

export interface AuthEnvironmentConfig {
  type: AuthType;
  token_env?: string;
  username_env?: string;
  password_env?: string;
  api_key_env?: string;
  header_name?: string;
  header_value_env?: string;
}

export interface GenerationPayload {
  selected_operation_keys: string[];
  client_type: ClientType;
  auth_config: AuthEnvironmentConfig;
  rule_template_id: number;
  skill_ids: number[];
  supplement?: string;
}

export interface GenerationLimits {
  max_operations: number;
  max_spec_size: number;
  ai_batch_size: number;
  max_versions: number;
}

export const listProjects = (params?: { skip?: number; limit?: number }): Promise<{ total: number; items: AutoTestProject[] }> =>
  request.get('/auto-test/projects', { params });

export const getGenerationOptions = (): Promise<{
  limits: GenerationLimits;
  rules: { id: number; name: string; description?: string; purpose: string }[];
  skills: { id: number; name: string; description?: string; category: string; purpose: string }[];
}> => request.get('/auto-test/projects/generation-options');

export const uploadProject = (file: File, name: string): Promise<AutoTestProject> => {
  const form = new FormData();
  form.append('file', file);
  form.append('name', name);
  return request.post('/auto-test/projects', form);
};

export const importPostmanProject = (collection_uid: string, name: string): Promise<AutoTestProject> =>
  request.post('/auto-test/projects/import-postman', { collection_uid, name });

export const importPytestProject = (file: File, name: string): Promise<AutoTestProject> => {
  const form = new FormData();
  form.append('file', file);
  form.append('name', name);
  return request.post('/auto-test/projects/import-scripts', form);
};

export const getProject = (id: number): Promise<AutoTestProject> =>
  request.get(`/auto-test/projects/${id}`);

export const deleteProject = (id: number): Promise<void> =>
  request.delete(`/auto-test/projects/${id}`);

export const createVersion = (projectId: number, data: GenerationPayload): Promise<GenerationVersion> =>
  request.post(`/auto-test/projects/${projectId}/versions`, data);

export const listVersions = (projectId: number): Promise<{ total: number; items: GenerationVersion[] }> =>
  request.get(`/auto-test/projects/${projectId}/versions`);

export const getVersion = (projectId: number, versionId: number): Promise<GenerationVersion> =>
  request.get(`/auto-test/projects/${projectId}/versions/${versionId}`);

export const regenerateVersion = (
  projectId: number,
  versionId: number,
  data: { selected_operation_keys: string[]; supplement?: string }
): Promise<GenerationVersion> =>
  request.post(`/auto-test/projects/${projectId}/versions/${versionId}/regenerate`, data);

export const previewVersionFile = (
  projectId: number,
  versionId: number,
  fileId: string
): Promise<{ id: string; path: string; language: string; size: number; content: string }> =>
  request.get(`/auto-test/projects/${projectId}/versions/${versionId}/files/${fileId}`);

export const applyScriptChangeset = (
  projectId: number,
  versionId: number,
  data: { expected_source_hash: string; description?: string; changes: Array<{ path: string; content: string | null }> },
): Promise<GenerationVersion> =>
  request.post(`/auto-test/projects/${projectId}/versions/${versionId}/changesets`, data);

export const executeVersion = (
  projectId: number,
  versionId: number,
  data: { environment_profile_id: number; timeout_seconds: number },
): Promise<AutoTestExecution> =>
  request.post(`/auto-test/projects/${projectId}/versions/${versionId}/executions`, data);

export const getExecution = (projectId: number, executionId: number): Promise<AutoTestExecution> =>
  request.get(`/auto-test/projects/${projectId}/executions/${executionId}`);

export const listAutoTestExecutions = (): Promise<{ total: number; items: AutoTestExecution[] }> =>
  request.get('/auto-test/projects/executions');

export const listAutoTestSchedules = (includeArchived = false): Promise<{ total: number; items: AutoTestSchedule[] }> =>
  request.get('/auto-test/projects/schedules', { params: { include_archived: includeArchived } });

export const createAutoTestSchedule = (data: AutoTestSchedulePayload): Promise<AutoTestSchedule> =>
  request.post('/auto-test/projects/schedules', data);

export const updateAutoTestSchedule = (id: number, data: Partial<Omit<AutoTestSchedulePayload, 'project_id'>>): Promise<AutoTestSchedule> =>
  request.patch(`/auto-test/projects/schedules/${id}`, data);

export const runAutoTestSchedule = (id: number): Promise<AutoTestExecution> =>
  request.post(`/auto-test/projects/schedules/${id}/run`);

export const archiveAutoTestSchedule = (id: number): Promise<AutoTestSchedule> =>
  request.delete(`/auto-test/projects/schedules/${id}`);

export const proposeAIChanges = (projectId: number, versionId: number, prompt: string): Promise<AIChangeProposal> =>
  request.post(`/auto-test/projects/${projectId}/versions/${versionId}/ai-changes`, { prompt });

export const downloadVersion = (projectId: number, versionId: number): Promise<Blob> =>
  request.get(`/auto-test/projects/${projectId}/versions/${versionId}/download`, { responseType: 'blob' });
