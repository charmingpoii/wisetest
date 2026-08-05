import { createContext, useContext, useEffect, useId } from 'react';
import { Modal } from 'antd';

export interface WorkspaceContextValue {
  setTabDirty: (path: string, source: string, dirty: boolean) => void;
}

export const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);
export const WorkspacePaneContext = createContext<string | null>(null);

export function useUnsavedChanges(dirty: boolean) {
  const workspace = useContext(WorkspaceContext);
  const path = useContext(WorkspacePaneContext);
  const source = useId();

  useEffect(() => {
    if (!workspace || !path) return;
    workspace.setTabDirty(path, source, dirty);
    return () => workspace.setTabDirty(path, source, false);
  }, [dirty, path, source, workspace]);
}

export function confirmDiscardChanges(content = '未保存的修改将无法恢复。') {
  return new Promise<boolean>((resolve) => {
    Modal.confirm({
      title: '放弃未保存的修改？',
      content,
      okText: '放弃修改',
      cancelText: '继续编辑',
      okButtonProps: { danger: true },
      onOk: () => resolve(true),
      onCancel: () => resolve(false),
    });
  });
}
