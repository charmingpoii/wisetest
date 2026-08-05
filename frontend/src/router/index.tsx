import { Suspense } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { Spin } from 'antd';
import { publicRoutes } from './routes';
import PrivateWorkspace from './PrivateWorkspace';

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

          <Route path="*" element={<PrivateWorkspace />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}

export default AppRouter;
