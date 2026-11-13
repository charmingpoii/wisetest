import { ApiOutlined, ClockCircleOutlined, DesktopOutlined, SettingOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { useLocation, useNavigate } from 'react-router-dom';

import './index.css';

const items = [
  { key: 'api', label: '接口自动化', path: '/auto-test/projects', icon: <ApiOutlined /> },
  { key: 'ui', label: 'UI 自动化', path: '/auto-test/ui', icon: <DesktopOutlined /> },
  { key: 'load', label: '压力测试', path: '/auto-test/load', icon: <ThunderboltOutlined />, badge: '规划中' },
  { key: 'execution', label: '执行记录', path: '/auto-test/ui?panel=execution', icon: <ClockCircleOutlined /> },
  { key: 'environment', label: '环境配置', path: '/auto-test/ui?panel=environments', icon: <SettingOutlined /> },
];

export default function AutomationModuleNav() {
  const location = useLocation();
  const navigate = useNavigate();
  const panel = new URLSearchParams(location.search).get('panel');
  const active = location.pathname.startsWith('/auto-test/ui')
    ? panel === 'execution' ? 'execution' : panel === 'environments' ? 'environment' : 'ui'
    : location.pathname.startsWith('/auto-test/load')
      ? 'load'
      : 'api';

  return (
    <nav className="automation-module-nav" aria-label="自动化测试模块">
      <div className="automation-module-topbar">
        <div className="automation-module-brand">
          <span className="automation-module-mark">AT</span>
          <span>自动化测试工作台</span>
        </div>
        <span className="automation-module-context">AI 驱动的测试资产全生命周期</span>
      </div>
      <div className="automation-module-links">
        {items.map((item) => (
          <button
            type="button"
            key={item.key}
            className={active === item.key ? 'active' : ''}
            onClick={() => navigate(item.path)}
          >
            {item.icon}
            <span>{item.label}</span>
            {item.badge && <small>{item.badge}</small>}
          </button>
        ))}
      </div>
    </nav>
  );
}
