import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';

import { useAuthStore } from '@/stores/authStore';
import AutoTestManage from './index';

const project = {
  id: 7,
  name: '订单接口脚本',
  document_type: 'openapi' as const,
  source_name: 'openapi.json',
  source_size: 1024,
  operation_count: 1,
  parse_warnings: [],
  auth_schemes: [{ name: 'bearerAuth', scheme: 'bearer' }],
  operations: [{
    operation_key: 'get_orders',
    group: 'Orders',
    name: '查询订单',
    method: 'GET',
    path: '/orders/{id}',
    parameters: [],
    responses: { 200: { description: 'ok' } },
    examples: [],
    variables: ['id'],
    auth: [],
  }],
  created_at: '2026-07-17T08:00:00',
  updated_at: '2026-07-17T08:00:00',
};

const api = vi.hoisted(() => ({
  listProjects: vi.fn(),
  uploadProject: vi.fn(),
  getProject: vi.fn(),
  listVersions: vi.fn(),
  getVersion: vi.fn(),
  deleteProject: vi.fn(),
  createVersion: vi.fn(),
  regenerateVersion: vi.fn(),
  previewVersionFile: vi.fn(),
  downloadVersion: vi.fn(),
  getGenerationOptions: vi.fn(),
}));

vi.mock('@/api/autoTest', () => api);

const renderPage = () => render(<MemoryRouter initialEntries={['/auto-test/projects']}><AutoTestManage /></MemoryRouter>);

describe('AutoTestManage', () => {
  afterEach(() => cleanup());

  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({
      user: { id: 1, username: 'admin', is_superuser: true } as never,
      permissions: ['auto_test:view', 'auto_test:create', 'auto_test:generate', 'auto_test:export', 'auto_test:delete'],
    });
    api.listProjects.mockResolvedValue({ total: 1, items: [{ ...project, operations: [] }] });
    api.uploadProject.mockResolvedValue(project);
    api.getProject.mockResolvedValue(project);
    api.listVersions.mockResolvedValue({ total: 0, items: [] });
    api.getGenerationOptions.mockResolvedValue({
      limits: { max_operations: 80, max_spec_size: 1048576, ai_batch_size: 8, max_versions: 4 },
      rules: [{ id: 1, name: '接口规则', purpose: 'api_automation' }],
      skills: [{ id: 2, name: '鉴权技能', category: 'api', purpose: 'api_automation' }],
    });
  });

  it('lists projects and opens the version detail state', async () => {
    renderPage();
    expect(await screen.findByText('订单接口脚本')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /查看/ }));
    await waitFor(() => expect(api.getProject).toHaveBeenCalledWith(7));
    expect(await screen.findByText('文档已解析，尚未生成版本')).toBeInTheDocument();
  });

  it('uploads, parses and confirms selected operations in the wizard', async () => {
    const { container } = renderPage();
    await screen.findByText('订单接口脚本');
    fireEvent.click(screen.getByRole('button', { name: /AI 生成脚本/ }));
    expect(await screen.findByText(/最大 1 MB/)).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText('例如：订单服务接口测试'), { target: { value: '订单接口脚本' } });
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(['{}'], 'openapi.json', { type: 'application/json' });
    fireEvent.change(input, { target: { files: [file] } });
    fireEvent.click(screen.getByRole('button', { name: '解析文档' }));

    await waitFor(() => expect(api.uploadProject).toHaveBeenCalledWith(file, '订单接口脚本'));
    expect(await screen.findByText('查询订单')).toBeInTheDocument();
    expect(screen.getByText('1 / 1')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '配置生成' }));
    expect(await screen.findByText('数据发送提示')).toBeInTheDocument();
    expect(screen.getByText('pytest + httpx')).toBeInTheDocument();
  });

  it('shows successful raw JSON repair diagnostics in version detail', async () => {
    api.listVersions.mockResolvedValue({
      total: 1,
      items: [{
        id: 12,
        project_id: 7,
        version_number: 2,
        status: 'completed',
        selected_operation_keys: ['get_orders'],
        regenerate_operation_keys: ['get_orders'],
        client_type: 'httpx',
        auth_config: { type: 'none' },
        skill_ids: [],
        skill_snapshots: [],
        generation_manifest: {
          files: [],
          warnings: [],
          selected_operation_keys: ['get_orders'],
          validation: { status: 'passed', issues: [], summary: { python_files: 1, tests: 2, operations: 1, covered_operations: 1 } },
          ai_diagnostics: [{
            batch: 1,
            operation_keys: ['get_orders'],
            success_mode: 'raw_json_repair',
            attempts: [
              { mode: 'structured_json', latency_ms: 30000, result: 'failed', error_category: 'timeout', error_summary: '模型请求超时' },
              { mode: 'raw_json_repair', latency_ms: 1200, result: 'success' },
            ],
          }],
          ai_skipped_operation_keys: ['get_health'],
          deduplication: { removed_scenarios: 1 },
        },
        validation_results: { status: 'passed', issues: [], summary: { python_files: 1, tests: 2, operations: 1, covered_operations: 1 } },
        operation_count: 1,
        test_count: 2,
        warning_count: 0,
        created_at: '2026-07-20T08:00:00',
        updated_at: '2026-07-20T08:00:00',
      }],
    });

    renderPage();
    await screen.findByText('订单接口脚本');
    fireEvent.click(screen.getByRole('button', { name: /查看/ }));
    expect(await screen.findByText('AI 场景优化')).toBeInTheDocument();
    expect(screen.getByText(/跳过 AI：1 个接口；移除可执行行为重复场景：1 个/)).toBeInTheDocument();
    fireEvent.click(await screen.findByText('AI 生成诊断 (1)'));
    expect(await screen.findByText('第 1 批：兼容模式修复成功')).toBeInTheDocument();
    expect(screen.getByText(/structured_json · 30000ms · timeout/)).toBeInTheDocument();
  });
});
