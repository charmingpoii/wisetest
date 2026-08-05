import { Tabs, Tooltip } from 'antd';

import './index.css';

export interface WorkspaceTab {
  path: string;
  title: string;
  closable: boolean;
  dirty: boolean;
}
interface WorkspaceTabBarProps {
  tabs: WorkspaceTab[];
  activePath: string;
  onChange: (path: string) => void;
  onClose: (path: string) => void;
}

export default function WorkspaceTabBar({ tabs, activePath, onChange, onClose }: WorkspaceTabBarProps) {
  return (
    <div className="workspace-tabbar-wrap" aria-label="工作区页签">
      <Tabs
        className="workspace-tabbar"
        type="editable-card"
        hideAdd
        size="small"
        activeKey={activePath}
        onChange={onChange}
        onEdit={(targetKey, action) => {
          if (action === 'remove') onClose(String(targetKey));
        }}
        items={tabs.map((tab) => ({
          key: tab.path,
          closable: tab.closable,
          label: (
            <span className="workspace-tab-label">
              <span>{tab.title}</span>
              {tab.dirty && (
                <Tooltip title="有未保存的修改">
                  <span className="workspace-tab-dirty" aria-label="有未保存的修改" />
                </Tooltip>
              )}
            </span>
          ),
        }))}
      />
    </div>
  );
}
