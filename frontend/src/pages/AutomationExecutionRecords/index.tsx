import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Card, Drawer, Space, Table, Tag, Typography, message } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import { listAutoTestExecutions } from '@/api/autoTest';
import { getUIArtifact, listUIExecutionTasks } from '@/api/uiTest';
import { useAuthStore } from '@/stores/authStore';
import PageHeader from '@/components/PageHeader';
import './index.css';

type Row = { key: string; id: number; source: string; name: string; status: string; aggregate: Record<string, number | undefined>; created_at: string; detail: unknown; report?: string };
const labels: Record<string, string> = { passed: '通过', failed: '失败', infrastructure_error: '环境异常', queued: '排队中', running: '执行中', baseline_pending: '待确认基线', cancelled: '已取消', skipped_overlap: '跳过重叠' };

export default function AutomationExecutionRecords() {
  const hasPermission = useAuthStore((state) => state.hasPermission);
  const [rows, setRows] = useState<Row[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<Row>();
  const load = useCallback(async () => {
    setLoading(true);
    const results = await Promise.allSettled([
      hasPermission('auto_test:view') ? listAutoTestExecutions() : Promise.resolve({ items: [] }),
      hasPermission('ui_test:view') ? listUIExecutionTasks() : Promise.resolve({ items: [] }),
    ]);
    const next: Row[] = [];
    const [api, ui] = results;
    if (api.status === 'fulfilled') api.value.items.forEach((task) => next.push({ key: 'api-' + task.id, id: task.id, source: '接口自动化', name: '项目 #' + task.project_id + ' · 执行 #' + task.id, status: task.status, aggregate: task.aggregate, created_at: task.created_at, detail: task }));
    if (ui.status === 'fulfilled') ui.value.items.forEach((task) => next.push({ key: 'ui-' + task.id, id: task.id, source: 'UI 自动化', name: task.name, status: task.status, aggregate: task.aggregate, created_at: task.created_at, detail: task, report: task.report_url ? '/ui-test/execution-tasks/' + task.id + '/report' : undefined }));
    setRows(next.sort((a, b) => b.created_at.localeCompare(a.created_at)));
    setError(results.some((item) => item.status === 'rejected') ? '部分执行记录加载失败，请刷新重试。' : '');
    setLoading(false);
  }, [hasPermission]);
  useEffect(() => { void load(); }, [load]);
  const downloadReport = async (row: Row) => {
    try {
      const blob = await getUIArtifact(row.report!);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = 'ui-test-' + row.id + '.html';
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch { message.error('报告下载失败'); }
  };
  return <div className="automation-records-page">
    <PageHeader title="执行记录" subtitle="接口与 UI 自动化各最近 100 次真实执行，包含手动和定时任务" extra={<Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>刷新</Button>} />
    {error && <Alert type="warning" showIcon message={error} />}
    <Card>
      <Table<Row> rowKey="key" dataSource={rows} loading={loading} pagination={{ pageSize: 12 }} scroll={{ x: 900 }} locale={{ emptyText: '暂无执行记录，请先运行自动化测试' }} columns={[
        { title: '来源', dataIndex: 'source', width: 125, filters: [{ text: '接口自动化', value: '接口自动化' }, { text: 'UI 自动化', value: 'UI 自动化' }], onFilter: (value, row) => row.source === value },
        { title: '执行任务', dataIndex: 'name', ellipsis: true },
        { title: '状态', dataIndex: 'status', width: 130, render: (value: string) => <Tag color={value === 'passed' ? 'success' : ['failed', 'infrastructure_error'].includes(value) ? 'error' : 'default'}>{labels[value] || value}</Tag> },
        { title: '通过 / 失败 / 总计', width: 160, render: (_, row) => [row.aggregate.passed ?? 0, row.aggregate.failed ?? 0, row.aggregate.total ?? 0].join(' / ') },
        { title: '创建时间', dataIndex: 'created_at', width: 185, render: (value: string) => new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : value + 'Z').toLocaleString('zh-CN', { hour12: false }) },
        { title: '操作', width: 160, render: (_, row) => <Space><Button type="link" onClick={() => setSelected(row)}>详情</Button>{row.report && <Button type="link" onClick={() => void downloadReport(row)}>报告</Button>}</Space> },
      ]} />
    </Card>
    <Drawer title={selected?.name || '执行详情'} width={720} open={!!selected} onClose={() => setSelected(undefined)}>
      <Typography.Paragraph>执行证据和诊断结果</Typography.Paragraph>
      <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(selected?.detail, null, 2)}</pre>
    </Drawer>
  </div>;
}
