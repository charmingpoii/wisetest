import { Button, Dropdown, Space, Popconfirm } from 'antd';
import { MoreOutlined } from '@ant-design/icons';
import type { ReactNode } from 'react';

interface ActionItem {
  key: string;
  icon?: ReactNode;
  label?: string;
  onClick?: () => void;
  disabled?: boolean;
  danger?: boolean;
  confirmTitle?: string;
  confirmDescription?: string;
}

interface ActionButtonGroupProps {
  actions?: ActionItem[];
  moreActions?: ActionItem[];
  size?: 'small' | 'middle';
}

export default function ActionButtonGroup({
  actions = [],
  moreActions = [],
  size = 'small',
}: ActionButtonGroupProps) {
  const renderButton = (action: ActionItem) => {
    const button = (
      <Button
        key={action.key}
        type="text"
        size={size}
        icon={action.icon}
        onClick={action.onClick}
        disabled={action.disabled}
        danger={action.danger}
      >
        {action.label}
      </Button>
    );

    if (action.confirmTitle) {
      return (
        <Popconfirm
          key={action.key}
          title={action.confirmTitle}
          description={action.confirmDescription}
          onConfirm={action.onClick}
          okButtonProps={{ danger: action.danger }}
        >
          {button}
        </Popconfirm>
      );
    }

    return button;
  };

  return (
    <Space size={0}>
      {actions.map(renderButton)}
      {moreActions.length > 0 && (
        <Dropdown
          menu={{
            items: moreActions.map((action) => ({
              key: action.key,
              icon: action.icon,
              label: action.label,
              disabled: action.disabled,
              danger: action.danger,
            })),
            onClick: ({ key }) => {
              const action = moreActions.find((a) => a.key === key);
              action?.onClick?.();
            },
          }}
          placement="bottomRight"
        >
          <Button type="text" size={size} icon={<MoreOutlined />} />
        </Dropdown>
      )}
    </Space>
  );
}
