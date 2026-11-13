import { useState, useEffect } from 'react';
import { Menu as AntMenu } from 'antd';
import { useLocation, useNavigate } from 'react-router-dom';
import { useMenuStore } from '@/stores/menuStore';
import {
  DashboardOutlined,
  FileTextOutlined,
  SearchOutlined,
  MessageOutlined,
  UserOutlined,
  SafetyOutlined,
  BookOutlined,
  ExperimentOutlined,
  FileProtectOutlined,
  AuditOutlined,
  ReadOutlined,
  RobotOutlined,
  ApiOutlined,
  DesktopOutlined,
  ThunderboltOutlined,
  ClockCircleOutlined,
  SettingOutlined,
} from '@ant-design/icons';

const iconMap: Record<string, React.ReactNode> = {
  DashboardOutlined: <DashboardOutlined />,
  FileTextOutlined: <FileTextOutlined />,
  SearchOutlined: <SearchOutlined />,
  MessageOutlined: <MessageOutlined />,
  UserOutlined: <UserOutlined />,
  SafetyOutlined: <SafetyOutlined />,
  BookOutlined: <BookOutlined />,
  ExperimentOutlined: <ExperimentOutlined />,
  FileProtectOutlined: <FileProtectOutlined />,
  AuditOutlined: <AuditOutlined />,
  ReadOutlined: <ReadOutlined />,
  RobotOutlined: <RobotOutlined />,
  ApiOutlined: <ApiOutlined />,
  DesktopOutlined: <DesktopOutlined />,
  ThunderboltOutlined: <ThunderboltOutlined />,
  ClockCircleOutlined: <ClockCircleOutlined />,
  SettingOutlined: <SettingOutlined />,
};

function buildMenuItems(menus: any[]): any[] {
  return menus.map((menu: any) => {
    const children: any[] | undefined = menu.children?.length ? buildMenuItems(menu.children) : undefined;
    return {
      key: menu.path || menu.id.toString(),
      icon: iconMap[menu.icon] || undefined,
      label: menu.name,
      children,
    };
  });
}

export default function Sidebar() {
  const { menus } = useMenuStore();
  const location = useLocation();
  const navigate = useNavigate();
  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);
  const [openKeys, setOpenKeys] = useState<string[]>([]);

  useEffect(() => {
    setSelectedKeys([location.pathname]);
    // Auto open parent
    const parentPaths: string[] = [];
    function findParent(list: any[], target: string) {
      for (const m of list) {
        if (m.children) {
          if (m.children.some((c: any) => c.path === target)) {
            parentPaths.push(m.path || m.id.toString());
          }
          findParent(m.children, target);
        }
      }
    }
    findParent(menus, location.pathname);
    setOpenKeys((prev) => Array.from(new Set([...prev, ...parentPaths])));
  }, [location.pathname, menus]);

  const items = buildMenuItems(menus);

  return (
    <AntMenu
      mode="inline"
      theme="dark"
      selectedKeys={selectedKeys}
      openKeys={openKeys}
      onOpenChange={setOpenKeys}
      items={items}
      onClick={({ key }) => {
        if (key.startsWith('/')) {
          navigate(key);
        }
      }}
      style={{ height: '100%', borderRight: 0 }}
    />
  );
}
