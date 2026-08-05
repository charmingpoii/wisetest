import { useState } from 'react';
import { Layout } from 'antd';
import Sidebar from './Sidebar';
import Header from './Header';
import BrandLogo from '../BrandLogo';
import './index.css';

const { Content, Sider } = Layout;

interface AppLayoutProps {
  children: React.ReactNode;
  tabBar?: React.ReactNode;
  onRequestLogout?: () => void;
}

export default function AppLayout({ children, tabBar, onRequestLogout }: AppLayoutProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [isMobile, setIsMobile] = useState(false);
  return (
    <Layout className="app-shell">
      <Sider
        className="app-sidebar"
        width={224}
        collapsible
        collapsed={collapsed}
        onCollapse={setCollapsed}
        breakpoint="lg"
        onBreakpoint={(broken) => setIsMobile(broken)}
        collapsedWidth={isMobile ? 0 : 64}
        trigger={null}
        theme="dark"
        style={{ zIndex: 10 }}
      >
        <div
          className="app-brand"
          style={{
            justifyContent: collapsed ? 'center' : 'flex-start',
            padding: collapsed ? 0 : '0 20px',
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
      <Layout className="app-main">
        <Header
          collapsed={collapsed}
          onCollapse={setCollapsed}
          isMobile={isMobile}
          onRequestLogout={onRequestLogout}
        />
        {tabBar}
        <Content
          className={`app-content${isMobile ? ' app-content-mobile' : ''}${tabBar ? ' app-content-workspace' : ''}`}
        >
          {children}
        </Content>
      </Layout>
    </Layout>
  );
}
