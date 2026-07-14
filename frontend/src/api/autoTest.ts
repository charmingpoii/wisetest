import request from './request';

export interface AutoTestReport {
  id: number;
  name: string;
  source: string;
  source_path?: string;
  status: string;
  total: number;
  passed: number;
  failed: number;
  skipped: number;
  scripts_path?: string;
  report_path?: string;
  report_md_path?: string;
  error_message?: string;
  created_by?: number;
  created_at: string;
  updated_at: string;
}

export interface AutoTestReportList {
  total: number;
  items: AutoTestReport[];
}

export const listReports = (params?: { skip?: number; limit?: number }): Promise<AutoTestReportList> => {
  return request.get('/auto-tests', { params });
};

export const generateFromOpenAPI = (data: { openapi_url: string; name?: string }): Promise<AutoTestReport> => {
  return request.post('/auto-tests/from-openapi', data);
};

export const generateFromUpload = (file: File, name?: string): Promise<AutoTestReport> => {
  const formData = new FormData();
  formData.append('file', file);
  if (name) {
    formData.append('name', name);
  }
  return request.post('/auto-tests/from-upload', formData);
};

export const getReport = (id: number): Promise<AutoTestReport> => {
  return request.get(`/auto-tests/${id}`);
};

export const rerunReport = (id: number): Promise<AutoTestReport> => {
  return request.post(`/auto-tests/${id}/run`);
};

export const deleteReport = (id: number): Promise<void> => {
  return request.delete(`/auto-tests/${id}`);
};

export const downloadReport = (id: number, format: 'html' | 'md' = 'html'): string => {
  return `/api/auto-tests/${id}/download?format=${format}`;
};
