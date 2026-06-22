import { Suspense, useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { Spin } from 'antd';
import { useAuthStore } from '@/stores/authStore';
import { useMenuStore } from '@/stores/menuStore';
import Layout from '@/components/Layout';
import { publicRoutes, privateRoutes } from './routes';
import { getUserMenus, getMe } from '@/api/auth';

function RouteGuard({ children }: { children: React.ReactNode }) {
  const { isAuthenticated } = useAuthStore();

  useEffect(() => {
    if (isAuthenticated) {
      // Fetch user menus and permissions
      getUserMenus().then((menus: any) => {
        useMenuStore.getState().setMenus(menus || []);
        // Extract all permission codes from menus
        const perms: string[] = [];
        function extractPerms(list: any[]) {
          list.forEach((m) => {
            if (m.permissions) {
              m.permissions.forEach((p: any) => perms.push(p.code));
            }
            if (m.children) extractPerms(m.children);
          });
        }
        extractPerms(menus || []);
        useAuthStore.getState().setPermissions(perms);
      });
      // Refresh user info
      getMe().then((user) => {
        useAuthStore.setState({ user });
      });
    }
  }, [isAuthenticated]);

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return <Layout>{children}</Layout>;
}

function AppRouter() {
  return (
    <BrowserRouter>
      <Suspense
        fallback={
          <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}>
            <Spin size="large" tip="加载中..." />
          </div>
        }
      >
        <Routes>
          {/* Public */}
          {publicRoutes.map((route) => (
            <Route key={route.path} path={route.path} element={route.element as React.ReactElement} />
          ))}

          {/* Private */}
          {privateRoutes.map((route) => (
            <Route
              key={route.path}
              path={route.path}
              element={
                <RouteGuard>
                  {route.element as React.ReactElement}
                </RouteGuard>
              }
            />
          ))}

          {/* Fallback */}
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}

export default AppRouter;
