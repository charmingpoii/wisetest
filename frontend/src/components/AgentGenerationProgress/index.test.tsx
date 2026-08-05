import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { GenerationRun } from '@/api/testcase';
import AgentGenerationProgress from './index';
import {
  getCurrentWorkflowAgent,
  getWorkflowRound,
} from './workflow';

describe('AgentGenerationProgress', () => {
  afterEach(() => cleanup());

  it('maps the persisted run status to the current Agent', () => {
    expect(getCurrentWorkflowAgent({ status: 'retrieving', run_id: 1, outline_id: 1 })).toBe('retriever');
    expect(getCurrentWorkflowAgent({ status: 'generating', current_agent: 'generator', run_id: 1, outline_id: 1 })).toBe('generator');
  });

  it('derives the visible retry round from real Agent log attempts', () => {
    expect(getWorkflowRound([
      { agent: 'generator', event: 'start', message: 'attempt=0, scenes=4' },
      { agent: 'reviewer', event: 'completed', meta: { attempt: 0 } },
      { agent: 'generator', event: 'start', message: 'attempt=1, scenes=1' },
    ])).toBe(2);
  });

  it('shows the quality feedback loop and translated run trace for a retry', () => {
    const run: GenerationRun = {
      run_id: 7,
      outline_id: 12,
      status: 'generating',
      current_agent: 'generator',
      generated_count: 6,
      progress: { total_scenes: 4, processed_scenes: 3, review_round: 1 },
      created_at: '2026-07-21T08:00:00Z',
      updated_at: '2026-07-21T08:00:10Z',
      logs: [
        { timestamp: '2026-07-21T08:00:01Z', agent: 'parser', event: 'completed', meta: { scene_count: 4 } },
        { timestamp: '2026-07-21T08:00:05Z', agent: 'reviewer', event: 'completed', meta: { attempt: 0, passed: 3, total: 4 } },
        { timestamp: '2026-07-21T08:00:09Z', agent: 'generator', event: 'targets_selected', meta: { attempt: 1, target_scenes: [3] } },
      ],
    };

    render(<AgentGenerationProgress open run={run} onClose={() => undefined} />);

    expect(screen.getByText('GeneratorAgent 正在执行')).toBeInTheDocument();
    expect(screen.getByText('生成与检查闭环，第 2 轮')).toBeInTheDocument();
    expect(screen.getByText('已解析 4 个测试点')).toBeInTheDocument();
    expect(screen.getByText('第 2 轮处理 1 个测试点')).toBeInTheDocument();
  });

  it('keeps the timestamp and log text in one full-width timeline content block', () => {
    const run: GenerationRun = {
      run_id: 9,
      outline_id: 12,
      status: 'retrieving',
      current_agent: 'retriever',
      logs: [
        {
          timestamp: '2026-07-21T08:00:01Z',
          agent: 'retriever',
          event: 'scene_retrieved',
          scene_index: 0,
          meta: { knowledge_chars: 1280 },
        },
      ],
    };

    render(<AgentGenerationProgress open run={run} onClose={() => undefined} />);

    const trace = screen.getByLabelText('协同运行轨迹');
    expect(trace.querySelector('.ant-timeline-item-label')).not.toBeInTheDocument();
    const item = within(trace).getByText('RetrieverAgent').closest('.agent-progress-log-item');
    expect(item).toContainElement(within(trace).getByText('16:00:01'));
    expect(item).toContainElement(within(trace).getByText('检索到 1280 字业务知识'));
  });

  it('keeps the complete workflow visible after the run finishes', () => {
    const run: GenerationRun = {
      run_id: 8,
      outline_id: 12,
      status: 'completed',
      generated_count: 10,
      progress: { total_scenes: 10, processed_scenes: 10 },
      logs: [
        { agent: 'formatter', event: 'completed', meta: { case_count: 10 } },
      ],
    };

    render(<AgentGenerationProgress open run={run} onClose={() => undefined} />);

    expect(screen.getByText('六个 Agent 已完成协同加工')).toBeInTheDocument();
    expect(screen.getByText('已入库并导出 10 条测试用例')).toBeInTheDocument();
    expect(screen.getByText('协同完成')).toBeInTheDocument();
  });

  it('shows planner fallback diagnostics and can cancel an active run', async () => {
    const onCancelGeneration = vi.fn().mockResolvedValue(undefined);
    const run: GenerationRun = {
      run_id: 10,
      outline_id: 12,
      status: 'planning',
      current_agent: 'planner',
      logs: [{
        agent: 'planner',
        event: 'batch_fallback',
        meta: { batch: 2, error_type: 'APITimeoutError' },
      }, {
        agent: 'planner',
        event: 'partial_fallback',
        meta: { fallback_batches: 1, fallback_scenes: 10 },
      }],
    };

    render(
      <AgentGenerationProgress
        open
        run={run}
        onClose={() => undefined}
        onCancelGeneration={onCancelGeneration}
      />,
    );

    expect(screen.getByText('Planner 有 1 个批次使用规则回退')).toBeInTheDocument();
    expect(screen.getByText('第 2 批结构化响应失败，已使用规则基线（APITimeoutError）')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /终止生成/ }));
    fireEvent.click(await screen.findByRole('button', { name: /^(OK|确 定)$/ }));
    await waitFor(() => expect(onCancelGeneration).toHaveBeenCalledOnce());
  });

  it('shows scene-level plan constraints and reviewer evidence', () => {
    const run: GenerationRun = {
      run_id: 11,
      outline_id: 12,
      status: 'partial_failed',
      plan_summary: {
        '0': {
          scene_index: 0,
          base_count: 2,
          target_count: 3,
          max_count: 4,
          condition_facts: [{
            predicate: 'has_auth_or_roles',
            matched: true,
            matched_by: 'rule',
            evidence: 'matched keyword: 登录',
          }],
          constraints: [{
            item_type: 'skill',
            item_id: 'authentication',
            required: true,
            priority: 800,
            source_type: 'skill',
            source_id: '5',
            apply_when: 'has_auth_or_roles',
            matched: true,
            matched_by: 'rule',
            evidence: 'matched keyword: 登录',
          }],
          retrieval_plan: { enabled: true, top_k: 4, query_terms: ['鉴权'] },
          diagnostics: ['target_count expanded from 2 to 3'],
        },
      },
      review_summary: {
        '0': {
          scene_index: 0,
          passed: false,
          skill_checks: [{
            item_type: 'skill',
            item_id: 'authentication',
            covered: true,
            evidence_case_indices: [1],
          }],
          missing_required_items: ['coverage:negative'],
          replace_case_indices: [0],
          additional_count: 1,
        },
      },
    };

    render(<AgentGenerationProgress open run={run} onClose={() => undefined} />);
    fireEvent.click(screen.getByText('测试点 1'));

    expect(screen.getByText('Top 4')).toBeInTheDocument();
    expect(screen.getByText('has_auth_or_roles')).toBeInTheDocument();
    expect(screen.getByText('Skill 5 · 优先级 800')).toBeInTheDocument();
    expect(screen.getByText('证据用例 2')).toBeInTheDocument();
    expect(screen.getByText(/当前缺口 1 项/)).toBeInTheDocument();
  });
});
