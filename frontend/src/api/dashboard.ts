import request from './request';

export const getDashboardStats = () =>
  request.get('/dashboard/stats');

export const getDashboardRagStats = () =>
  request.get('/dashboard/stats/rag');

export const getDashboardTestCaseStats = () =>
  request.get('/dashboard/stats/testcase');
