import { useState, useEffect, useCallback } from 'react';
import {
  Card, Select, DatePicker, Button, message,
} from 'antd';
import dayjs from 'dayjs';
import { ReloadOutlined, SearchOutlined } from '@ant-design/icons';
import { getAuditLogs } from '@/api/audit';
import PageHeader from '@/components/PageHeader';
import DataTable from '@/components/DataTable';
import StatusTag from '@/components/StatusTag';

const { RangePicker } = DatePicker;

const actionMapping: Record<string, { text: string; color: string }> = {
  create: { text: '创建', color: 'success' },
  update: { text: '更新', color: 'processing' },
  delete: { text: '删除', color: 'error' },
};

const resourceTypeMap: Record<string, string> = {
  rule_template: '规则模板',
  document: '文档',
  document_category: '文档分类',
  testcase: '测试用例',
  user: '用户',
  role: '角色',
};

export default function AuditLogManage() {
  const [logs, setLogs] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [total, setTotal] = useState(0);
  const [pagination, setPagination] = useState({ current: 1, pageSize: 20 });

  const [action, setAction] = useState<string | undefined>(undefined);
  const [resourceType, setResourceType] = useState<string | undefined>(undefined);
  const [dateRange, setDateRange] = useState<[dayjs.Dayjs | null, dayjs.Dayjs | null] | null>(null);

  const fetchLogs = useCallback(async (page = 1, pageSize = 20) => {
    setLoading(true);
    try {
      const params: any = {
        skip: (page - 1) * pageSize,
        limit: pageSize,
      };
      if (action) params.action = action;
      if (resourceType) params.resource_type = resourceType;
      if (dateRange?.[0]) params.start_date = dateRange[0].format('YYYY-MM-DD');
      if (dateRange?.[1]) params.end_date = dateRange[1].format('YYYY-MM-DD');

      const res = await getAuditLogs(params);
      setLogs(res.items || []);
      setTotal(res.total || 0);
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '获取审计日志失败');
    } finally {
      setLoading(false);
    }
  }, [action, resourceType, dateRange]);

  useEffect(() => {
    fetchLogs(pagination.current, pagination.pageSize);
  }, [fetchLogs, pagination.current, pagination.pageSize]);

  const handleSearch = () => {
    setPagination({ ...pagination, current: 1 });
    fetchLogs(1, pagination.pageSize);
  };

  const handleReset = () => {
    setAction(undefined);
    setResourceType(undefined);
    setDateRange(null);
    setPagination({ current: 1, pageSize: 20 });
  };

  const columns = [
    {
      title: '操作时间',
      dataIndex: 'created_at',
      width: 170,
      render: (v: string) => (v ? dayjs(v).format('YYYY-MM-DD HH:mm:ss') : '-'),
    },
    {
      title: '操作用户',
      dataIndex: 'username',
      width: 120,
      render: (v: string) => v || '未知',
    },
    {
      title: '操作类型',
      dataIndex: 'action',
      width: 90,
      render: (v: string) => <StatusTag status={v} mapping={actionMapping} />,
    },
    {
      title: '资源类型',
      dataIndex: 'resource_type',
      width: 110,
      render: (v: string) => resourceTypeMap[v] || v,
    },
    {
      title: '资源名称',
      dataIndex: 'resource_name',
      ellipsis: true,
      render: (v: string) => v || '-',
    },
    {
      title: '详情',
      dataIndex: 'detail',
      ellipsis: true,
      render: (v: any) => (v ? JSON.stringify(v) : '-'),
    },
    {
      title: 'IP 地址',
      dataIndex: 'ip_address',
      width: 120,
      render: (v: string) => v || '-',
    },
  ];

  return (
    <div>
      <PageHeader title="审计日志" />

      <Card style={{ marginBottom: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <Select
            placeholder="操作类型"
            allowClear
            value={action}
            onChange={setAction}
            style={{ width: 120 }}
            options={[
              { label: '创建', value: 'create' },
              { label: '更新', value: 'update' },
              { label: '删除', value: 'delete' },
            ]}
          />
          <Select
            placeholder="资源类型"
            allowClear
            value={resourceType}
            onChange={setResourceType}
            style={{ width: 140 }}
            options={[
              { label: '规则模板', value: 'rule_template' },
              { label: '文档', value: 'document' },
              { label: '文档分类', value: 'document_category' },
              { label: '测试用例', value: 'testcase' },
            ]}
          />
          <RangePicker
            value={dateRange}
            onChange={(dates) => setDateRange(dates as any)}
            placeholder={['开始日期', '结束日期']}
          />
          <Button type="primary" icon={<SearchOutlined />} onClick={handleSearch}>
            查询
          </Button>
          <Button icon={<ReloadOutlined />} onClick={handleReset}>
            重置
          </Button>
        </div>
      </Card>

      <DataTable
        rowKey="id"
        columns={columns}
        dataSource={logs}
        loading={loading}
        pagination={{
          current: pagination.current,
          pageSize: pagination.pageSize,
          total,
          showSizeChanger: true,
          onChange: (page, size) => {
            setPagination({ current: page, pageSize: size || 20 });
          },
        }}
      />
    </div>
  );
}
