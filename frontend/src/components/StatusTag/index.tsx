import { Tag } from 'antd';

const defaultStatusMap: Record<string, { text: string; color: string }> = {
  completed: { text: '已完成', color: 'success' },
  success: { text: '成功', color: 'success' },
  approved: { text: '已通过', color: 'success' },
  active: { text: '启用', color: 'success' },
  enabled: { text: '启用', color: 'success' },
  public: { text: '公开', color: 'success' },
  system: { text: '系统', color: 'processing' },
  matched: { text: '已匹配', color: 'success' },

  pending: { text: '待处理', color: 'warning' },
  processing: { text: '处理中', color: 'processing' },
  generating: { text: '生成中', color: 'processing' },
  waiting: { text: '等待中', color: 'warning' },
  unmatched: { text: '未匹配', color: 'warning' },

  failed: { text: '失败', color: 'error' },
  error: { text: '错误', color: 'error' },
  rejected: { text: '已驳回', color: 'error' },
  disabled: { text: '停用', color: 'default' },
  inactive: { text: '未启用', color: 'default' },
  private: { text: '私有', color: 'default' },
  draft: { text: '草稿', color: 'default' },
};

interface StatusTagProps {
  status?: string;
  mapping?: Record<string, { text: string; color: string }>;
}

export default function StatusTag({ status, mapping = defaultStatusMap }: StatusTagProps) {
  const key = String(status || '').toLowerCase();
  const config = mapping[key] || { text: status || '-', color: 'default' };
  return <Tag color={config.color}>{config.text}</Tag>;
}
