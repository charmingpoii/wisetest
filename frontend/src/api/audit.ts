import request from './request';

export const getAuditLogs = (params?: {
  action?: string;
  resource_type?: string;
  start_date?: string;
  end_date?: string;
  skip?: number;
  limit?: number;
}) => request.get('/audit-logs', { params });
