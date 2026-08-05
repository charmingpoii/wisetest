import { Layout, Dropdown, Space, Badge, Avatar, Button, Tooltip } from 'antd';
import {
  LogoutOutlined,
  UserOutlined,
  BellOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
} from '@ant-design/icons';
import { useAuthStore } from '@/stores/authStore';
import { useNavigate } from 'react-router-dom';

const { Header: AntHeader } = Layout;

interface HeaderProps {
  collapsed: boolean;
  onCollapse: (collapsed: boolean) => void;
  isMobile?: boolean;
  onRequestLogout?: () => void;
}

export default function Header({ collapsed, onCollapse, isMobile, onRequestLogout }: HeaderProps) {
  const { user, logout } = useAuthStore();
  const navigate = useNavigate();

  const handleLogout = () => {
    if (onRequestLogout) {
      onRequestLogout();
      return;
    }
    logout();
    navigate('/login');
  };

  const items = [
    {
      key: 'profile',
      label: (
        <Space>
          <UserOutlined />
          {user?.full_name || user?.username}
        </Space>
      ),
      disabled: true,
    },
    { type: 'divider' as const },
    {
      key: 'logout',
      label: (
        <Space onClick={handleLogout} style={{ cursor: 'pointer' }}>
          <LogoutOutlined />
          退出登录
        </Space>
      ),
    },
  ];

  return (
    <AntHeader
      className="app-header"
    >
      <Tooltip title={collapsed ? '展开导航' : '收起导航'}>
        <Button
          type="text"
          aria-label={collapsed ? '展开导航' : '收起导航'}
          icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
          onClick={() => onCollapse(!collapsed)}
          className="app-header-icon-button"
        />
      </Tooltip>

      <Space size={12}>
        <Tooltip title="通知">
          <Button type="text" aria-label="通知" className="app-header-icon-button">
            <Badge dot offset={[1, -1]}>
              <BellOutlined />
            </Badge>
          </Button>
        </Tooltip>
        <Dropdown menu={{ items }} placement="bottomRight">
          <button type="button" className="app-account-trigger">
            <Avatar
              size="small"
              icon={<UserOutlined />}
              className="app-account-avatar"
            />
            {!isMobile && (
              <span>{user?.full_name || user?.username}</span>
            )}
          </button>
        </Dropdown>
      </Space>
    </AntHeader>
  );
}
