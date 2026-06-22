import { Layout, Dropdown, Space, Badge, theme } from 'antd';
import { LogoutOutlined, UserOutlined, BellOutlined } from '@ant-design/icons';
import { useAuthStore } from '@/stores/authStore';
import { useNavigate } from 'react-router-dom';

const { Header: AntHeader } = Layout;

export default function Header() {
  const { user, logout } = useAuthStore();
  const navigate = useNavigate();
  const { token } = theme.useToken();

  const handleLogout = () => {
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
      style={{
        padding: '0 24px',
        background: token.colorBgContainer,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        boxShadow: '0 1px 4px rgba(0,0,0,0.1)',
        zIndex: 1,
      }}
    >
      <div style={{ fontSize: 18, fontWeight: 600 }}>
        🧪 智能测试平台
      </div>
      <Space size={24}>
        <Badge dot>
          <BellOutlined style={{ fontSize: 18, cursor: 'pointer' }} />
        </Badge>
        <Dropdown menu={{ items }} placement="bottomRight">
          <Space style={{ cursor: 'pointer' }}>
            <UserOutlined />
            <span>{user?.full_name || user?.username}</span>
          </Space>
        </Dropdown>
      </Space>
    </AntHeader>
  );
}
