import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import TestCaseReviewDrawer from './index';
import { MemoryRouter } from 'react-router-dom';
import { listModelConnections } from '@/api/modelConnection';

const api = vi.hoisted(() => ({
  getOutlineScenes: vi.fn(),
  getOutlineTestCases: vi.fn(),
  matchTestCase: vi.fn(),
  approveTestCase: vi.fn(),
  batchApproveTestCases: vi.fn(),
  finishOutlineReview: vi.fn(),
  regenerateTestCase: vi.fn(),
  regenerateScene: vi.fn(),
}));

vi.mock('@/api/testcase', () => api);
vi.mock('@/api/modelConnection', () => ({ listModelConnections: vi.fn().mockResolvedValue({ default: { name: 'DeepSeek', model: 'deepseek-chat', available: true }, items: [] }) }));

const scenes = [
  {
    index: 0,
    scene: '正常登录',
    requirement: '登录功能',
    case_count: 1,
    approved_count: 1,
    rejected_count: 0,
  },
  {
    index: 1,
    scene: '无权限访问',
    requirement: '权限校验',
    case_count: 0,
    approved_count: 0,
    rejected_count: 0,
  },
  {
    index: 2,
    scene: '密码过期',
    requirement: '登录功能',
    case_count: 0,
    approved_count: 0,
    rejected_count: 0,
  },
];

const casesByScene = {
  0: [{
    id: 100,
    title: '正常登录用例',
    priority: 'P0',
    expected_result: '登录成功',
    scene_index: 0,
    matched_by: 'ai',
    approval_status: 'approved',
  }],
  1: [],
  2: [],
} as const;

function renderDrawer() {
  return render(
    <MemoryRouter><TestCaseReviewDrawer
      outlineId={9}
      outlineTitle="登录审批"
      visible
      onClose={vi.fn()}
    /></MemoryRouter>
  );
}

function clickScenePanel(sceneIndex: number) {
  const heading = document.getElementById(`scene-header-${sceneIndex}`);
  expect(heading).not.toBeNull();
  fireEvent.click(heading!.closest('.ant-collapse-header')!);
}

describe('TestCaseReviewDrawer', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(listModelConnections).mockResolvedValue({ default: { id: null, name: 'DeepSeek', model: 'deepseek-chat', available: true }, items: [] });
    Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', {
      configurable: true,
      value: vi.fn(),
    });
    api.getOutlineScenes.mockResolvedValue(scenes);
    api.getOutlineTestCases.mockImplementation((_: number, params: { scene_index: number }) => (
      Promise.resolve({ items: casesByScene[params.scene_index as keyof typeof casesByScene] || [] })
    ));
    api.regenerateScene.mockResolvedValue({ message: '测试点已重新生成' });
  });

  afterEach(() => cleanup());

  it('loads a scene when Collapse returns its string key', async () => {
    renderDrawer();
    expect(await screen.findByText('遗漏 2')).toBeInTheDocument();

    clickScenePanel(0);

    await waitFor(() => expect(api.getOutlineTestCases).toHaveBeenCalledWith(9, {
      scene_index: 0,
      limit: 500,
    }));
    expect(await screen.findByText('正常登录用例')).toBeInTheDocument();
  });

  it('keeps omission navigation available while jumping between scenes', async () => {
    renderDrawer();
    expect(await screen.findByText('遗漏 2')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '下一个遗漏测试点' }));

    await waitFor(() => expect(api.getOutlineTestCases).toHaveBeenCalledWith(9, {
      scene_index: 2,
      limit: 500,
    }));
    expect(document.getElementById('scene-header-2')?.closest('.ant-collapse-item'))
      .toHaveClass('ant-collapse-item-active');
    expect(screen.getByLabelText('遗漏测试点导航')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '上一个遗漏测试点' })).toBeEnabled();
  });

  it('can locate the only uncovered scene', async () => {
    api.getOutlineScenes.mockResolvedValueOnce(
      scenes.map((scene) => (scene.index === 1 ? scene : { ...scene, case_count: 1 })),
    );

    renderDrawer();
    expect(await screen.findByText('遗漏 1')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '定位当前遗漏测试点' }));

    await waitFor(() => expect(api.getOutlineTestCases).toHaveBeenCalledWith(9, {
      scene_index: 1,
      limit: 500,
    }));
    expect(document.getElementById('scene-header-1')?.closest('.ant-collapse-item'))
      .toHaveClass('ant-collapse-item-active');
  });

  it('selects the next uncovered scene after regeneration fills the current one', async () => {
    const refreshedScenes = scenes.map((scene) => (
      scene.index === 1 ? { ...scene, case_count: 1 } : scene
    ));
    api.getOutlineScenes
      .mockResolvedValueOnce(scenes)
      .mockResolvedValueOnce(refreshedScenes);

    renderDrawer();
    expect(await screen.findByText('遗漏 2')).toBeInTheDocument();

    const sceneHeading = document.getElementById('scene-header-1')!;
    fireEvent.click(within(sceneHeading).getByRole('button', { name: /重新生成/ }));
    const modalTitle = await screen.findByText('重新生成该测试点的用例');
    const modal = modalTitle.closest('.ant-modal-content')!;
    fireEvent.click(within(modal as HTMLElement).getByRole('button', { name: '重新生成' }));

    await waitFor(() => expect(api.regenerateScene).toHaveBeenCalledWith(9, 1, '', null));
    expect(await screen.findByText('遗漏 1')).toBeInTheDocument();
    const omissionSelect = screen.getByRole('combobox', { name: '当前遗漏测试点' });
    await waitFor(() => expect(omissionSelect.closest('.ant-select'))
      .toHaveTextContent('[2] 密码过期'));
  });

  it('closes the narrow-screen tree after selecting a scene', async () => {
    renderDrawer();
    await screen.findByText('遗漏 2');

    fireEvent.click(document.querySelector('.testcase-review-tree-trigger')!);
    const sidebar = document.querySelector('.testcase-review-sidebar')!;
    expect(sidebar).toHaveClass('is-open');

    const tree = sidebar.querySelector('.ant-tree')!;
    fireEvent.click(within(tree as HTMLElement).getByText('登录功能'));

    await waitFor(() => expect(sidebar).not.toHaveClass('is-open'));
    expect(api.getOutlineTestCases).toHaveBeenCalledWith(9, { scene_index: 0, limit: 500 });
  });
});
