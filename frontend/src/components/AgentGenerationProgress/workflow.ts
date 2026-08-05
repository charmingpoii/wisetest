import type { AgentLog, AgentName, GenerationRun } from '@/api/testcase';

export type WorkflowAgent = Exclude<AgentName, 'orchestrator'>;

const STATUS_AGENT: Record<string, WorkflowAgent | undefined> = {
  parsing: 'parser',
  planning: 'planner',
  retrieving: 'retriever',
  generating: 'generator',
  reviewing: 'reviewer',
  formatting: 'formatter',
};

export const getCurrentWorkflowAgent = (run: GenerationRun | null): WorkflowAgent | undefined => {
  const current = run?.current_agent;
  if (current && current !== 'orchestrator') return current as WorkflowAgent;
  return run ? STATUS_AGENT[run.status] : undefined;
};

const getAttempt = (log: AgentLog): number | null => {
  const metaAttempt = log.meta?.attempt;
  if (typeof metaAttempt === 'number') return metaAttempt;
  const match = log.message?.match(/attempt=(\d+)/);
  return match ? Number(match[1]) : null;
};

export const getWorkflowRound = (logs: AgentLog[] = []): number => {
  const attempts = logs
    .filter((log) => log.agent === 'generator' || log.agent === 'reviewer')
    .map(getAttempt)
    .filter((attempt): attempt is number => attempt !== null);
  return attempts.length > 0 ? Math.max(...attempts) + 1 : 1;
};
