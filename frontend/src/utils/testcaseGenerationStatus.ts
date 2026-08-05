const USABLE_RESULT_STATUSES = new Set(['completed', 'partial_failed', 'cancelled']);

export const canAccessGeneratedCases = (status?: string) =>
  USABLE_RESULT_STATUSES.has(status || '');
