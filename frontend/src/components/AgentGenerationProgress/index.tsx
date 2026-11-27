import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Collapse,
  Descriptions,
  Empty,
  Modal,
  Popconfirm,
  Progress,
  Space,
  Steps,
  Switch,
  Tag,
  Timeline,
  Typography,
} from 'antd';
import type { StepsProps } from 'antd';
import {
  BulbOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  DatabaseOutlined,
  ExportOutlined,
  FileSearchOutlined,
  RobotOutlined,
  SafetyCertificateOutlined,
  StopOutlined,
  SyncOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';

import type { AgentLog, GenerationRun } from '@/api/testcase';
import {
  getCurrentWorkflowAgent,
  getWorkflowRound,
  type WorkflowAgent,
} from './workflow';
import './index.css';
import GenerationQualityReport from '@/components/GenerationQualityReport';

interface AgentGenerationProgressProps {
  open: boolean;
  run: GenerationRun | null;
  onClose: () => void;
  onCancelGeneration?: () => Promise<void> | void;
}

interface AgentDefinition {
  key: WorkflowAgent;
  title: string;
  label: string;
  icon: React.ReactNode;
  description: string;
}

const AGENTS: AgentDefinition[] = [
  {
    key: 'parser',
    title: '解析',
    label: 'ParserAgent',
    icon: <FileSearchOutlined />,
    description: '将测试大纲解析为结构化测试点，并保留迭代与目录归属。',
  },
  {
    key: 'planner',
    title: '规划',
    label: 'PlannerAgent',
    icon: <BulbOutlined />,
    description: '按场景风险规划覆盖维度、优先级和目标用例数量。',
  },
  {
    key: 'retriever',
    title: '检索',
    label: 'RetrieverAgent',
    icon: <DatabaseOutlined />,
    description: '针对每个测试点检索相关业务知识，为生成提供事实依据。',
  },
  {
    key: 'generator',
    title: '生成',
    label: 'GeneratorAgent',
    icon: <RobotOutlined />,
    description: '结合规划、知识、规则与技能，并行生成结构化测试用例。',
  },
  {
    key: 'reviewer',
    title: '检查',
    label: 'ReviewerAgent',
    icon: <SafetyCertificateOutlined />,
    description: '检查重复、遗漏和模糊结果，未通过场景会定向返回生成。',
  },
  {
    key: 'formatter',
    title: '导出',
    label: 'FormatterAgent',
    icon: <ExportOutlined />,
    description: '完成全局去重、结构校验、数据入库和Excel标准化输出。',
  },
];

const AGENT_LABELS: Record<string, string> = {
  orchestrator: '协调器',
  parser: 'ParserAgent',
  planner: 'PlannerAgent',
  retriever: 'RetrieverAgent',
  generator: 'GeneratorAgent',
  reviewer: 'ReviewerAgent',
  formatter: 'FormatterAgent',
};

const EVENT_LABELS: Record<string, string> = {
  start: '开始执行',
  completed: '执行完成',
  fallback: '启用规则基线',
  batch_fallback: '批次规划回退',
  batch_partial_fallback: '批次部分回退',
  partial_fallback: '部分场景回退',
  scene_retrieved: '完成场景检索',
  targets_selected: '确定生成范围',
  review_passed: '质量评审通过',
  review_max_rounds: '达到最大评审轮次',
  failed: '执行失败',
  error: '运行异常',
};

const getCompletedAgents = (run: GenerationRun | null, currentAgent?: WorkflowAgent) => {
  const completed = new Set<WorkflowAgent>();
  (run?.logs || []).forEach((log) => {
    if (log.event === 'completed' && AGENTS.some((agent) => agent.key === log.agent)) {
      completed.add(log.agent as WorkflowAgent);
    }
  });

  if (run?.status === 'completed') {
    AGENTS.forEach((agent) => completed.add(agent.key));
  } else if (currentAgent) {
    const currentIndex = AGENTS.findIndex((agent) => agent.key === currentAgent);
    AGENTS.slice(0, currentIndex).forEach((agent) => completed.add(agent.key));
  }
  return completed;
};

const formatLogMessage = (log: AgentLog): string => {
  const meta = log.meta || {};
  if (log.agent === 'parser' && log.event === 'completed' && typeof meta.scene_count === 'number') {
    return `已解析 ${meta.scene_count} 个测试点`;
  }
  if (log.agent === 'planner' && log.event === 'completed') {
    const mode = meta.count_mode === 'adaptive' ? '自适应数量' : '固定数量';
    const target = typeof meta.total_target === 'number' && meta.total_target > 0
      ? `，目标 ${meta.total_target} 条用例`
      : `，${mode}`;
    return `覆盖策略规划完成${target}`;
  }
  if (log.agent === 'planner' && log.event === 'batch_fallback') {
    const batch = typeof meta.batch === 'number' ? `第 ${meta.batch} 批` : '规划批次';
    const errorType = typeof meta.error_type === 'string' ? `（${meta.error_type}）` : '';
    return `${batch}结构化响应失败，已使用规则基线${errorType}`;
  }
  if (log.agent === 'planner' && log.event === 'batch_partial_fallback') {
    const missing = Array.isArray(meta.missing_scene_indices) ? meta.missing_scene_indices.length : 0;
    return `该批遗漏 ${missing} 个测试点，已使用规则基线补齐`;
  }
  if (log.agent === 'retriever' && log.event === 'scene_retrieved') {
    const chars = typeof meta.knowledge_chars === 'number' ? meta.knowledge_chars : 0;
    return `检索到 ${chars} 字业务知识`;
  }
  if (log.agent === 'generator' && log.event === 'targets_selected') {
    const attempt = typeof meta.attempt === 'number' ? meta.attempt + 1 : 1;
    const targets = Array.isArray(meta.target_scenes) ? meta.target_scenes.length : 0;
    return `第 ${attempt} 轮处理 ${targets} 个测试点`;
  }
  if (log.agent === 'generator' && log.event === 'completed') {
    const processed = typeof meta.processed === 'number' ? meta.processed : 0;
    const total = typeof meta.total === 'number' ? meta.total : 0;
    return `已完成 ${processed}/${total} 个测试点的用例生成`;
  }
  if (log.agent === 'reviewer' && log.event === 'completed') {
    const attempt = typeof meta.attempt === 'number' ? meta.attempt + 1 : 1;
    const passed = typeof meta.passed === 'number' ? meta.passed : 0;
    const total = typeof meta.total === 'number' ? meta.total : 0;
    return `第 ${attempt} 轮检查通过 ${passed}/${total} 个测试点`;
  }
  if (log.agent === 'formatter' && log.event === 'completed' && typeof meta.case_count === 'number') {
    return `已入库并导出 ${meta.case_count} 条测试用例`;
  }
  if (log.agent === 'orchestrator' && log.event === 'review_passed') {
    return '所有测试点均通过质量检查';
  }
  return log.message || EVENT_LABELS[log.event] || '状态已更新';
};

const getLogColor = (log: AgentLog) => {
  if (log.event === 'error' || log.event === 'failed') return 'red';
  if (log.event.includes('fallback')) return 'orange';
  if (log.event === 'completed' || log.event === 'review_passed') return 'green';
  if (log.agent === 'orchestrator') return 'blue';
  return 'gray';
};

const getElapsedText = (run: GenerationRun | null) => {
  if (!run?.created_at) return '-';
  const end = run.updated_at ? dayjs(run.updated_at) : dayjs();
  const seconds = Math.max(0, end.diff(dayjs(run.created_at), 'second'));
  if (seconds < 60) return `${seconds} 秒`;
  return `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`;
};

const getRunStatus = (status?: string) => {
  if (status === 'completed') return { color: 'success', text: '协同完成' };
  if (status === 'partial_failed') return { color: 'warning', text: '部分完成' };
  if (status === 'failed') return { color: 'error', text: '运行失败' };
  if (status === 'cancelled') return { color: 'default', text: '已终止' };
  if (!status || status === 'pending') return { color: 'default', text: '准备中' };
  return { color: 'processing', text: '协同处理中' };
};

const constraintTypeLabel: Record<string, string> = {
  coverage: '覆盖',
  methodology: '方法论',
  skill: '技能检查',
};

const renderSceneDetails = (run: GenerationRun) => {
  const plans = Object.values(run.plan_summary || {}).sort((left, right) => left.scene_index - right.scene_index);
  if (plans.length === 0) return null;
  return (
    <section className="agent-progress-scene-section" aria-label="场景规划与验收">
      <Typography.Text strong>场景规划与验收</Typography.Text>
      <Collapse
        size="small"
        items={plans.map((plan) => {
          const review = run.review_summary?.[String(plan.scene_index)];
          const activeConstraints = (plan.constraints || []).filter((item) => item.matched);
          const checks = [
            ...(review?.coverage_checks || []),
            ...(review?.methodology_checks || []),
            ...(review?.skill_checks || []),
          ];
          return {
            key: String(plan.scene_index),
            label: (
              <div className="agent-progress-scene-label">
                <span>测试点 {plan.scene_index + 1}</span>
                <span>{plan.base_count ?? '-'} → {plan.target_count ?? '-'}</span>
                {review && <Tag color={review.passed ? 'success' : 'warning'}>{review.passed ? '已覆盖' : '有缺口'}</Tag>}
              </div>
            ),
            children: (
              <div className="agent-progress-scene-detail">
                <Descriptions size="small" column={{ xs: 1, sm: 2, md: 3 }}>
                  <Descriptions.Item label="基础数量">{plan.base_count ?? '-'}</Descriptions.Item>
                  <Descriptions.Item label="调整后数量">{plan.target_count ?? '-'}</Descriptions.Item>
                  <Descriptions.Item label="最终上限">{plan.max_count ?? '-'}</Descriptions.Item>
                  <Descriptions.Item label="实际检索">
                    {plan.retrieval_plan?.enabled ? `Top ${plan.retrieval_plan.top_k || 1}` : '未启用'}
                  </Descriptions.Item>
                  <Descriptions.Item label="查询词" span={2}>
                    {(plan.retrieval_plan?.query_terms || []).join('、') || '-'}
                  </Descriptions.Item>
                </Descriptions>

                {(plan.condition_facts || []).length > 0 && (
                  <div className="agent-progress-detail-block">
                    <Typography.Text type="secondary">条件判断</Typography.Text>
                    <div className="agent-progress-fact-list">
                      {(plan.condition_facts || []).map((fact) => (
                        <div key={fact.predicate}>
                          <Tag color={fact.matched ? 'success' : 'default'}>{fact.matched ? '命中' : '未命中'}</Tag>
                          <code>{fact.predicate}</code>
                          <span>{fact.matched_by} · {fact.evidence}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="agent-progress-detail-block">
                  <Typography.Text type="secondary">激活约束</Typography.Text>
                  {activeConstraints.length === 0 ? (
                    <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无激活约束" />
                  ) : (
                    <div className="agent-progress-constraint-list">
                      {activeConstraints.map((constraint) => {
                        const check = checks.find((item) => item.item_type === constraint.item_type && item.item_id === constraint.item_id);
                        return (
                          <div key={`${constraint.item_type}:${constraint.item_id}`}>
                            <Tag>{constraintTypeLabel[constraint.item_type] || constraint.item_type}</Tag>
                            <code>{constraint.item_id}</code>
                            <span>{constraint.source_type === 'skill' ? `Skill ${constraint.source_id || '-'} · 优先级 ${constraint.priority}` : 'Rule'}</span>
                            <Tag color={check?.covered ? 'success' : constraint.required ? 'warning' : 'default'}>
                              {check?.covered ? `证据用例 ${(check.evidence_case_indices || []).map((index) => index + 1).join('、')}` : constraint.required ? '待验收' : '可选'}
                            </Tag>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                {(plan.diagnostics || []).length > 0 && (
                  <Alert type="warning" showIcon message="Planner 诊断" description={(plan.diagnostics || []).join('；')} />
                )}
                {review && !review.passed && (
                  <Alert
                    type="warning"
                    showIcon
                    message={`当前缺口 ${(review.missing_required_items || []).length} 项，建议补充 ${review.additional_count || 0} 条`}
                    description={[
                      (review.missing_required_items || []).join('、'),
                      (review.replace_case_indices || []).length > 0 ? `替换用例 ${(review.replace_case_indices || []).map((index) => index + 1).join('、')}` : '',
                      review.suggestions || '',
                    ].filter(Boolean).join('；')}
                  />
                )}
              </div>
            ),
          };
        })}
      />
    </section>
  );
};

export default function AgentGenerationProgress({
  open,
  run,
  onClose,
  onCancelGeneration,
}: AgentGenerationProgressProps) {
  const [followLogs, setFollowLogs] = useState(true);
  const [cancelling, setCancelling] = useState(false);
  const logContainerRef = useRef<HTMLDivElement>(null);
  const logs = run?.logs || [];
  const currentAgent = getCurrentWorkflowAgent(run);
  const currentDefinition = AGENTS.find((agent) => agent.key === currentAgent);
  const completedAgents = useMemo(
    () => getCompletedAgents(run, currentAgent),
    [run, currentAgent],
  );
  const round = getWorkflowRound(logs);
  const isRetry = round > 1 && (currentAgent === 'generator' || currentAgent === 'reviewer');
  const totalScenes = run?.progress?.total_scenes || 0;
  const processedScenes = run?.progress?.processed_scenes || 0;
  const percent = totalScenes > 0
    ? Math.min(100, Math.round((processedScenes / totalScenes) * 100))
    : 0;
  const runStatus = getRunStatus(run?.status);
  const plannerFallbackLogs = logs.filter(
    (log) => log.agent === 'planner'
      && (log.event === 'batch_fallback' || log.event === 'batch_partial_fallback'),
  );
  const isActive = Boolean(
    run && !['completed', 'partial_failed', 'failed', 'cancelled'].includes(run.status),
  );

  const handleCancelGeneration = async () => {
    if (!onCancelGeneration) return;
    setCancelling(true);
    try {
      await onCancelGeneration();
    } finally {
      setCancelling(false);
    }
  };

  useEffect(() => {
    if (!open) setFollowLogs(true);
  }, [open]);

  useEffect(() => {
    if (followLogs && logContainerRef.current) {
      logContainerRef.current.scrollTop = logContainerRef.current.scrollHeight;
    }
  }, [logs.length, followLogs]);

  const stepItems: StepsProps['items'] = AGENTS.map((agent) => {
    let status: 'wait' | 'process' | 'finish' | 'error' = 'wait';
    if (run?.status === 'failed' && currentAgent === agent.key) status = 'error';
    else if (currentAgent === agent.key && run?.status !== 'completed') status = 'process';
    else if (completedAgents.has(agent.key)) status = 'finish';
    return {
      title: agent.title,
      description: agent.label,
      icon: agent.icon,
      status,
    };
  });

  const activeTitle = run?.status === 'completed'
    ? '六个 Agent 已完成协同加工'
    : run?.status === 'partial_failed'
      ? '已保留结果，部分必测项未覆盖'
    : run?.status === 'failed'
      ? 'Agent 工作流运行失败'
    : run?.status === 'cancelled'
      ? '测试用例生成已终止'
      : currentDefinition
        ? `${currentDefinition.label} 正在执行`
        : 'Orchestrator 正在准备任务';

  return (
    <Modal
      title={
        <Space size={10}>
          <span>多Agent协同生成进度</span>
          <Tag color={runStatus.color}>{runStatus.text}</Tag>
          {isActive && onCancelGeneration && (
            <Popconfirm
              title="确认终止本次生成？"
              description="当前模型请求结束后将停止后续处理，已生成结果会保留。"
              onConfirm={handleCancelGeneration}
            >
              <Button danger size="small" icon={<StopOutlined />} loading={cancelling}>
                终止生成
              </Button>
            </Popconfirm>
          )}
        </Space>
      }
      open={open}
      footer={null}
      onCancel={onClose}
      width={980}
      className="agent-progress-modal"
      destroyOnHidden={false}
    >
      <section className="agent-progress-workflow" aria-label="Agent协同工作流">
        <Steps responsive={false} size="small" items={stepItems} />
      </section>

      <section
        className={`agent-progress-active ${run?.status === 'failed' ? 'is-error' : ''}`}
        aria-live="polite"
      >
        <div className="agent-progress-active-icon">
          {run?.status === 'completed' ? <CheckCircleOutlined /> : currentDefinition?.icon || <ClockCircleOutlined />}
        </div>
        <div className="agent-progress-active-copy">
          <Typography.Text strong>{activeTitle}</Typography.Text>
          <Typography.Text type="secondary">
            {run?.status === 'completed'
              ? '测试点已经过解析、规划、知识增强、生成、质量检查与标准化输出。'
              : run?.error_message || currentDefinition?.description || '正在初始化统一任务状态与运行轨迹。'}
          </Typography.Text>
        </div>
        {isRetry && (
          <Tag color="warning" icon={<SyncOutlined spin />} className="agent-progress-retry">
            生成与检查闭环，第 {round} 轮
          </Tag>
        )}
      </section>

      <section className="agent-progress-metrics" aria-label="运行指标">
        <div>
          <span>测试点进度</span>
          <strong>{processedScenes}/{totalScenes}</strong>
        </div>
        <div>
          <span>当前用例数</span>
          <strong>{run?.generated_count || 0}</strong>
        </div>
        <div>
          <span>生成检查轮次</span>
          <strong>第 {round} 轮</strong>
        </div>
        <div>
          <span>运行耗时</span>
          <strong>{getElapsedText(run)}</strong>
        </div>
      </section>

      <Progress
        percent={run?.status === 'completed' || run?.status === 'partial_failed' ? 100 : percent}
        status={run?.status === 'failed' ? 'exception' : run?.status === 'completed' ? 'success' : 'active'}
        size="small"
        aria-label="测试点处理进度"
      />

      {run?.status === 'failed' && (
        <Alert
          type="error"
          showIcon
          message="生成任务失败"
          description={run.error_message || '请查看运行轨迹中的失败信息后重试。'}
        />
      )}
      {run?.status === 'partial_failed' && (
        <Alert type="warning" showIcon message={run.error_message || '部分必测项在重试后仍未覆盖，已保留当前结果。'} />
      )}
      {run?.status === 'cancelled' && (
        <Alert type="info" showIcon message={run.error_message || '生成已由用户终止，已生成结果已保留。'} />
      )}
      {plannerFallbackLogs.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message={`Planner 有 ${plannerFallbackLogs.length} 个批次使用规则回退`}
          description="结构化响应为空、超时或字段不符合约定时会重试；重试后仍失败的批次已按规则基线继续生成。"
        />
      )}

      {run?.effective_config?.model != null && <Alert type="info" showIcon message={`本次模型：${String((run.effective_config.model as Record<string, unknown>).name || '')} · ${String((run.effective_config.model as Record<string, unknown>).model || '')}`} description="生成结果需人工评审后采纳。场景覆盖仅统计解析出的测试点，不代表完整需求覆盖。" />}
      {run && renderSceneDetails(run)}
      {run && <GenerationQualityReport run={run} />}

      <section className="agent-progress-log-section" aria-label="协同运行轨迹">
        <div className="agent-progress-log-heading">
          <div>
            <Typography.Text strong>协同运行轨迹</Typography.Text>
            <Typography.Text type="secondary">完整记录各Agent的输入处理与交接结果</Typography.Text>
          </div>
          <Space size={8}>
            <Typography.Text type="secondary">跟随最新</Typography.Text>
            <Switch size="small" checked={followLogs} onChange={setFollowLogs} />
          </Space>
        </div>

        <div
          ref={logContainerRef}
          className="agent-progress-logs"
          onScroll={(event) => {
            const element = event.currentTarget;
            const atBottom = element.scrollHeight - element.scrollTop - element.clientHeight < 24;
            if (atBottom !== followLogs) setFollowLogs(atBottom);
          }}
        >
          {logs.length === 0 ? (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="等待Agent提交运行轨迹" />
          ) : (
            <Timeline
              items={logs.map((log, index) => ({
                key: `${log.timestamp || 'log'}-${index}`,
                color: getLogColor(log),
                children: (
                  <div className="agent-progress-log-item">
                    <div className="agent-progress-log-meta">
                      <time dateTime={log.timestamp || undefined}>
                        {log.timestamp ? dayjs(log.timestamp).format('HH:mm:ss') : '-'}
                      </time>
                      <Typography.Text strong>{AGENT_LABELS[log.agent] || log.agent}</Typography.Text>
                      <Typography.Text type="secondary">{EVENT_LABELS[log.event] || log.event}</Typography.Text>
                      {log.scene_index != null && <Tag>测试点 {log.scene_index + 1}</Tag>}
                    </div>
                    <Typography.Text type="secondary" className="agent-progress-log-message">
                      {formatLogMessage(log)}
                    </Typography.Text>
                  </div>
                ),
              }))}
            />
          )}
        </div>
      </section>
    </Modal>
  );
}
