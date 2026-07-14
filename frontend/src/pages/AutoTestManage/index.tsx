import { useState, useEffect, useCallback } from 'react';
import {
  Table, Button, Input, Upload, Modal, message, Tag, Space, Popconfirm,
} from 'antd';
import {
  PlusOutlined, UploadOutlined, ReloadOutlined, DeleteOutlined,
  DownloadOutlined, FileTextOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { useAuthStore } from '@/stores/authStore';
import PageHeader from '@/components/PageHeader';
import {
  listReports,
  generateFromOpenAPI,
  generateFromUpload,
  deleteReport,
  rerunReport,
  downloadReport,
  type AutoTestReport,
} from '@/api/autoTest';

const statusMap: Record<string, { text: string; color: string }> = {
  pending: { text: '等待中', color: 'default' },
  running: { text: '运行中', color: 'processing' },
  completed: { text: '已完成', color: 'success' },
  failed: { text: '失败', color: 'error' },
};

export default function AutoTestManage() {
  const [reports, setReports] = useState<AutoTestReport[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalVisible, setModalVisible] = useState(false);
  const [openapiUrl, setOpenapiUrl] = useState('');
  const [reportName, setReportName] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const { hasPermission } = useAuthStore();

  const fetchReports = useCallback(async () => {
    setLoading(true);
    try {
      const res = await listReports();
      setReports(res.items || []);
    } catch (err) {
      // request interceptor handles message
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchReports();
  }, [fetchReports]);

  const handleGenerateFromURL = async () => {
    if (!openapiUrl.trim()) {
      message.warning('请输入 OpenAPI JSON URL');
      return;
    }
    setSubmitting(true);
    try {
      await generateFromOpenAPI({ openapi_url: openapiUrl.trim(), name: reportName || undefined });
      message.success('报告生成任务已提交');
      setModalVisible(false);
      setOpenapiUrl('');
      setReportName('');
      fetchReports();
    } finally {
      setSubmitting(false);
    }
  };

  const handleUpload = async (file: File) => {
    try {
      await generateFromUpload(file, file.name.replace('.json', ''));
      message.success('报告生成任务已提交');
      fetchReports();
    } catch {
      // ignore
    }
    return false;
  };

  const handleRerun = async (id: number) => {
    try {
      await rerunReport(id);
      message.success('重新运行成功');
      fetchReports();
    } catch {
      // ignore
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await deleteReport(id);
      message.success('删除成功');
      fetchReports();
    } catch {
      // ignore
    }
  };

  const columns = [
    {
      title: 'ID',
      dataIndex: 'id',
      width: 60,
    },
    {
      title: '报告名称',
      dataIndex: 'name',
      ellipsis: true,
    },
    {
      title: '来源',
      dataIndex: 'source',
      width: 120,
      render: (source: string) => (source === 'openapi.json' ? 'OpenAPI' : source),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (status: string) => {
        const cfg = statusMap[status] || { text: status, color: 'default' };
        return <Tag color={cfg.color}>{cfg.text}</Tag>;
      },
    },
    {
      title: '统计',
      width: 160,
      render: (_: unknown, record: AutoTestReport) => (
        <span>
          总 {record.total} / 通过 {record.passed} / 失败 {record.failed}
        </span>
      ),
    },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      width: 180,
      render: (v: string) => (v ? dayjs(v).format('YYYY-MM-DD HH:mm:ss') : '-'),
    },
    {
      title: '操作',
      width: 240,
      render: (_: unknown, record: AutoTestReport) => (
        <Space>
          {record.report_path && (
            <Button
              size="small"
              icon={<DownloadOutlined />}
              href={downloadReport(record.id, 'html')}
              target="_blank"
            >
              HTML
            </Button>
          )}
          {record.report_md_path && (
            <Button
              size="small"
              icon={<FileTextOutlined />}
              href={downloadReport(record.id, 'md')}
              target="_blank"
            >
              MD
            </Button>
          )}
          {hasPermission('auto_test:execute') && (
            <Button
              size="small"
              icon={<ReloadOutlined />}
              onClick={() => handleRerun(record.id)}
              loading={record.status === 'running'}
            >
              重跑
            </Button>
          )}
          {hasPermission('auto_test:delete') && (
            <Popconfirm
              title="确认删除"
              description="删除后将无法恢复，是否继续？"
              onConfirm={() => handleDelete(record.id)}
            >
              <Button size="small" danger icon={<DeleteOutlined />}>
                删除
              </Button>
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ];

  return (
    <div style={{ padding: 24 }}>
      <PageHeader title="测试报告" subtitle="基于接口文档自动生成并执行测试，输出 HTML / Markdown 报告" />

      <div style={{ marginBottom: 16, display: 'flex', gap: 12 }}>
        {hasPermission('auto_test:execute') && (
          <>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setModalVisible(true)}>
              从 OpenAPI URL 生成
            </Button>
            <Upload beforeUpload={handleUpload} showUploadList={false} accept=".json">
              <Button icon={<UploadOutlined />}>上传 OpenAPI JSON</Button>
            </Upload>
          </>
        )}
        <Button icon={<ReloadOutlined />} onClick={fetchReports} loading={loading}>
          刷新
        </Button>
      </div>

      <Table
        rowKey="id"
        columns={columns}
        dataSource={reports}
        loading={loading}
        pagination={{ pageSize: 10 }}
      />

      <Modal
        title="从 OpenAPI URL 生成测试报告"
        open={modalVisible}
        onOk={handleGenerateFromURL}
        onCancel={() => setModalVisible(false)}
        confirmLoading={submitting}
      >
        <div style={{ marginTop: 16 }}>
          <div style={{ marginBottom: 8 }}>报告名称（可选）</div>
          <Input
            placeholder="例如：登录模块接口测试"
            value={reportName}
            onChange={(e) => setReportName(e.target.value)}
            style={{ marginBottom: 16 }}
          />
          <div style={{ marginBottom: 8 }}>OpenAPI JSON URL</div>
          <Input
            placeholder="http://localhost:8000/openapi.json"
            value={openapiUrl}
            onChange={(e) => setOpenapiUrl(e.target.value)}
          />
        </div>
      </Modal>
    </div>
  );
}
