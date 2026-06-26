import { useState } from 'react';
import { Layout, theme } from 'antd';
import Sidebar from './Sidebar';
import Header from './Header';
import BrandLogo from '../BrandLogo';

const { Content, Sider } = Layout;

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const [collapsed, setCollapsed] = useState(false);
  const [isMobile, setIsMobile] = useState(false);
  const { token } = theme.useToken();

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider
        width={220}
        collapsible
        collapsed={collapsed}
        onCollapse={setCollapsed}
        breakpoint="lg"
        onBreakpoint={(broken) => setIsMobile(broken)}
        collapsedWidth={isMobile ? 0 : 72}
        trigger={null}
        theme="dark"
        style={{
          boxShadow: '2px 0 8px rgba(0, 0, 0, 0.08)',
          zIndex: 10,
        }}
      >
        <div
          style={{
            height: 64,
            display: 'flex',
            alignItems: 'center',
            justifyContent: collapsed ? 'center' : 'flex-start',
            padding: collapsed ? 0 : '0 20px',
            borderBottom: '1px solid rgba(255,255,255,0.08)',
          }}
        >
          <BrandLogo
            size={collapsed ? 28 : 32}
            showText={!collapsed}
            color="#fff"
          />
        </div>
        <Sidebar />
      </Sider>
      <Layout>
        <Header
          collapsed={collapsed}
          onCollapse={setCollapsed}
          isMobile={isMobile}
        />
        <Content
          style={{
            margin: isMobile ? 16 : 24,
            padding: isMobile ? 16 : 24,
            background: token.colorBgContainer,
            borderRadius: token.borderRadiusLG,
            minHeight: 280,
            overflow: 'auto',
          }}
        >
          {children}
        </Content>
      </Layout>
    </Layout>
  );
}
