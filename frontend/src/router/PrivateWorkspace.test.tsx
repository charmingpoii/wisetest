import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';

import { useAuthStore } from '@/stores/authStore';
import PrivateWorkspace from './PrivateWorkspace';
import { nextPathAfterClose } from './workspaceUtils';

const authApi = vi.hoisted(() => ({
  getUserMenus: vi.fn(),
  getMe: vi.fn(),
}));

vi.mock('@/api/auth', () => authApi);

vi.mock('@/components/Layout', () => ({
  default: ({ children, tabBar, onRequestLogout }: any) => (
    <div>
      {tabBar}
      <button onClick={onRequestLogout}>退出登录</button>
      {children}
    </div>
  ),
}));

vi.mock('./routes', async () => {
  const React = await import('react');
  const { useNavigate } = await import('react-router-dom');
  const { useUnsavedChanges } = await import('@/components/Workspace/context');

  function Dashboard() {
    return <div>看板页面</div>;
  }

  function AutoTestDraft() {
    const [value, setValue] = React.useState('');
    const navigate = useNavigate();
    useUnsavedChanges(Boolean(value));
    return (
      <div>
        <label htmlFor="draft-name">脚本名称</label>
        <input id="draft-name" value={value} onChange={(event) => setValue(event.target.value)} />
        <button onClick={() => navigate('/testcases/skills')}>去技能页面</button>
      </div>
    );
  }

  function SkillPage() {
    return <div>技能页面内容</div>;
  }

  return {
    publicRoutes: [],
    privateRoutes: [
      { path: '/', element: null },
      { path: '/dashboard', element: <Dashboard />, title: '系统看板', permission: 'dashboard:view' },
      { path: '/auto-test/projects', element: <AutoTestDraft />, title: '接口测试脚本', permission: 'auto_test:view' },
      { path: '/testcases/skills', element: <SkillPage />, title: '测试技能管理', permission: 'testcase:view' },
    ],
  };
});

const menus = [
  { id: 1, name: '系统看板', path: '/dashboard', sort_order: 1, is_visible: true, permissions: [{ id: 1, code: 'dashboard:view', name: '查看看板', action: 'view' }] },
  { id: 2, name: '接口测试脚本', path: '/auto-test/projects', sort_order: 2, is_visible: true, permissions: [{ id: 2, code: 'auto_test:view', name: '查看脚本', action: 'view' }] },
  { id: 3, name: '测试技能管理', path: '/testcases/skills', sort_order: 3, is_visible: true, permissions: [{ id: 3, code: 'testcase:view', name: '查看技能', action: 'view' }] },
];

describe('PrivateWorkspace', () => {
  afterEach(() => cleanup());

  beforeEach(() => {
    vi.clearAllMocks();
    authApi.getUserMenus.mockResolvedValue(menus);
    authApi.getMe.mockResolvedValue({ id: 1, username: 'admin', is_superuser: false });
    useAuthStore.setState({
      user: { id: 1, username: 'admin', is_superuser: false } as never,
      token: { access_token: 'token' } as never,
      isAuthenticated: true,
      permissions: [],
    });
  });

  it('keeps a dirty page mounted while switching to another tab', async () => {
    render(
      <MemoryRouter initialEntries={['/auto-test/projects']}>
        <PrivateWorkspace />
      </MemoryRouter>
    );

    const input = await screen.findByLabelText('脚本名称');
    fireEvent.change(input, { target: { value: '订单接口脚本' } });
    expect(input).toHaveValue('订单接口脚本');
    await waitFor(() => expect(screen.getByLabelText('有未保存的修改')).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: '去技能页面' }));
    expect(await screen.findByText('技能页面内容')).toBeVisible();

    fireEvent.click(screen.getByRole('tab', { name: /接口测试脚本/ }));
    await waitFor(() => expect(screen.getByLabelText('脚本名称')).toBeVisible());
    expect(screen.getByLabelText('脚本名称')).toHaveValue('订单接口脚本');

    const scriptTab = screen.getByRole('tab', { name: /接口测试脚本/ });
    const closeButton = scriptTab.parentElement?.querySelector('.ant-tabs-tab-remove') as HTMLElement;
    fireEvent.click(closeButton);
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('此页签有未保存的修改，关闭后将无法恢复。')).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: '继续编辑' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(screen.getByLabelText('脚本名称')).toHaveValue('订单接口脚本');

    const beforeUnload = new Event('beforeunload', { cancelable: true });
    expect(window.dispatchEvent(beforeUnload)).toBe(false);
    expect(beforeUnload.defaultPrevented).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: '退出登录' }));
    const logoutDialog = await screen.findByRole('dialog');
    expect(within(logoutDialog).getByText('仍有未保存的修改，退出后这些内容将无法恢复。')).toBeInTheDocument();
    fireEvent.click(within(logoutDialog).getByRole('button', { name: /取\s*消/ }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(useAuthStore.getState().isAuthenticated).toBe(true);
  });

  it('chooses the right neighbor, then the left neighbor, when closing tabs', () => {
    expect(nextPathAfterClose(['/dashboard', '/a', '/b'], '/a')).toBe('/b');
    expect(nextPathAfterClose(['/dashboard', '/a'], '/a')).toBe('/dashboard');
    expect(nextPathAfterClose(['/dashboard'], '/missing')).toBe('/dashboard');
  });
});
