import { Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Modal, Result, Spin } from 'antd';
import { HomeOutlined, ExclamationCircleFilled } from '@ant-design/icons';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';

import { getMe, getUserMenus } from '@/api/auth';
import AppLayout from '@/components/Layout';
import { WorkspaceContext, WorkspacePaneContext } from '@/components/Workspace/context';
import WorkspaceTabBar, { type WorkspaceTab } from '@/components/Workspace/WorkspaceTabBar';
import { useAuthStore } from '@/stores/authStore';
import { useMenuStore } from '@/stores/menuStore';
import { extractPermissionCodes } from './permissions';
import { privateRoutes, type RouteConfig } from './routes';
import { DASHBOARD_PATH, nextPathAfterClose } from './workspaceUtils';

const redirects: Record<string, string> = {
  '/': DASHBOARD_PATH,
  '/testcases': '/testcases/list',
  '/auto-test': '/auto-test/projects',
  '/auto-test/reports': '/auto-test/projects',
};

const pageRoutes = privateRoutes.filter((route) => route.title && !redirects[route.path]);

function routeFor(path: string) {
  return pageRoutes.find((route) => route.path === path);
}

export default function PrivateWorkspace() {
  const location = useLocation();
  const navigate = useNavigate();
  const { isAuthenticated, hasPermission, logout, permissions, user } = useAuthStore();
  const menus = useMenuStore((state) => state.flattenedMenus);
  const [permissionsLoaded, setPermissionsLoaded] = useState(false);
  const [openPaths, setOpenPaths] = useState<string[]>([DASHBOARD_PATH]);
  const [dirtySources, setDirtySources] = useState<Record<string, string[]>>({});

  useEffect(() => {
    let active = true;
    if (!isAuthenticated) {
      setPermissionsLoaded(true);
      return;
    }
    setPermissionsLoaded(false);
    Promise.all([getUserMenus(), getMe()])
      .then(([nextMenus, user]) => {
        if (!active) return;
        useMenuStore.getState().setMenus(nextMenus || []);
        useAuthStore.getState().setPermissions(extractPermissionCodes(nextMenus || []));
        useAuthStore.setState({ user });
      })
      .catch(() => {
        if (!active) return;
        useMenuStore.getState().setMenus([]);
        useAuthStore.getState().setPermissions([]);
      })
      .finally(() => {
        if (active) setPermissionsLoaded(true);
      });
    return () => {
      active = false;
    };
  }, [isAuthenticated]);

  const requestedPath = redirects[location.pathname] || location.pathname;
  const requestedRoute = routeFor(requestedPath);
  const canAccessRequested = Boolean(
    requestedRoute && (!requestedRoute.permission || hasPermission(requestedRoute.permission))
  );

  useEffect(() => {
    const redirect = redirects[location.pathname];
    if (redirect) navigate(redirect, { replace: true });
  }, [location.pathname, navigate]);

  useEffect(() => {
    if (!permissionsLoaded || !canAccessRequested) return;
    setOpenPaths((current) => current.includes(requestedPath) ? current : [...current, requestedPath]);
  }, [canAccessRequested, permissionsLoaded, requestedPath]);

  useEffect(() => {
    if (!permissionsLoaded) return;
    setOpenPaths((current) => {
      const allowed = current.filter((path) => {
        const route = routeFor(path);
        return route && (!route.permission || hasPermission(route.permission));
      });
      const dashboard = routeFor(DASHBOARD_PATH);
      const canAccessDashboard = dashboard && (!dashboard.permission || hasPermission(dashboard.permission));
      return canAccessDashboard && !allowed.includes(DASHBOARD_PATH) ? [DASHBOARD_PATH, ...allowed] : allowed;
    });
    setDirtySources((current) => Object.fromEntries(
      Object.entries(current).filter(([path]) => {
        const route = routeFor(path);
        return route && (!route.permission || hasPermission(route.permission));
      })
    ));
  }, [hasPermission, permissions, permissionsLoaded, user?.is_superuser]);

  const setTabDirty = useCallback((path: string, source: string, dirty: boolean) => {
    setDirtySources((current) => {
      const sources = current[path] || [];
      const alreadyDirty = sources.includes(source);
      if (alreadyDirty === dirty) return current;
      const nextSources = dirty ? [...sources, source] : sources.filter((item) => item !== source);
      if (!nextSources.length) {
        const next = { ...current };
        delete next[path];
        return next;
      }
      return { ...current, [path]: nextSources };
    });
  }, []);

  const clearTabDirty = useCallback((path: string) => {
    setDirtySources((current) => {
      if (!current[path]) return current;
      const next = { ...current };
      delete next[path];
      return next;
    });
  }, []);

  const removeTab = useCallback((path: string) => {
    if (path === DASHBOARD_PATH || !openPaths.includes(path)) return;
    const nextActive = nextPathAfterClose(openPaths, path);
    setOpenPaths((current) => current.filter((item) => item !== path));
    clearTabDirty(path);
    if (requestedPath === path) navigate(nextActive, { replace: true });
  }, [clearTabDirty, navigate, openPaths, requestedPath]);

  const closeTab = useCallback((path: string) => {
    if (!dirtySources[path]?.length) {
      removeTab(path);
      return;
    }
    Modal.confirm({
      title: '关闭页签？',
      icon: <ExclamationCircleFilled />,
      content: '此页签有未保存的修改，关闭后将无法恢复。',
      okText: '放弃修改并关闭',
      cancelText: '继续编辑',
      okButtonProps: { danger: true },
      onOk: () => removeTab(path),
    });
  }, [dirtySources, removeTab]);

  const hasDirtyTabs = Object.keys(dirtySources).length > 0;

  useEffect(() => {
    if (!hasDirtyTabs) return;
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [hasDirtyTabs]);

  const performLogout = useCallback(() => {
    setOpenPaths([DASHBOARD_PATH]);
    setDirtySources({});
    logout();
    navigate('/login', { replace: true });
  }, [logout, navigate]);

  const requestLogout = useCallback(() => {
    if (!hasDirtyTabs) {
      performLogout();
      return;
    }
    Modal.confirm({
      title: '退出登录？',
      icon: <ExclamationCircleFilled />,
      content: '仍有未保存的修改，退出后这些内容将无法恢复。',
      okText: '放弃修改并退出',
      cancelText: '取消',
      okButtonProps: { danger: true },
      onOk: performLogout,
    });
  }, [hasDirtyTabs, performLogout]);

  const accessibleOpenPaths = openPaths.filter((path) => {
    const route = routeFor(path);
    return route && (!route.permission || hasPermission(route.permission));
  });

  const tabs = useMemo<WorkspaceTab[]>(() => accessibleOpenPaths.map((path) => {
    const route = routeFor(path) as RouteConfig;
    const menuTitle = menus.find((menu) => menu.path === path)?.name;
    return {
      path,
      title: menuTitle || route.title || path,
      closable: path !== DASHBOARD_PATH,
      dirty: Boolean(dirtySources[path]?.length),
    };
  }), [accessibleOpenPaths, dirtySources, menus]);

  const workspace = useMemo(() => ({ setTabDirty }), [setTabDirty]);

  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (!permissionsLoaded) {
    return <div style={{ display: 'grid', placeItems: 'center', height: '100vh' }}><Spin size="large" /></div>;
  }

  const errorResult = !requestedRoute ? (
    <Result
      status="404"
      title="404"
      subTitle="页面不存在"
      extra={<Button type="primary" icon={<HomeOutlined />} onClick={() => navigate(DASHBOARD_PATH)}>返回看板</Button>}
    />
  ) : !canAccessRequested ? (
    <Result
      status="403"
      title="403"
      subTitle="您没有访问此页面的权限"
      extra={<Button type="primary" icon={<HomeOutlined />} onClick={() => navigate(DASHBOARD_PATH)}>返回看板</Button>}
    />
  ) : null;

  return (
    <WorkspaceContext.Provider value={workspace}>
      <AppLayout
        onRequestLogout={requestLogout}
        tabBar={
          <WorkspaceTabBar
            tabs={tabs}
            activePath={canAccessRequested ? requestedPath : ''}
            onChange={(path) => navigate(path)}
            onClose={closeTab}
          />
        }
      >
        {errorResult && (
          <div className="workspace-page-pane">
            {errorResult}
          </div>
        )}
        {accessibleOpenPaths.map((path) => {
          const route = routeFor(path);
          if (!route) return null;
          return (
            <WorkspacePaneContext.Provider value={path} key={path}>
              <div className="workspace-page-pane" hidden={Boolean(errorResult) || requestedPath !== path}>
                <Suspense fallback={<div style={{ display: 'grid', placeItems: 'center', minHeight: 280 }}><Spin /></div>}>
                  {route.element}
                </Suspense>
              </div>
            </WorkspacePaneContext.Provider>
          );
        })}
      </AppLayout>
    </WorkspaceContext.Provider>
  );
}
