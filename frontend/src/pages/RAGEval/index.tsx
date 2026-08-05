import { useEffect, useMemo, useState } from 'react';
import {
  Button,
  Card,
  Form,
  Input,
  message,
  Modal,
  Select,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { PlayCircleOutlined } from '@ant-design/icons';
import PageHeader from '@/components/PageHeader';
import { confirmDiscardChanges, useUnsavedChanges } from '@/components/Workspace/context';
import {
  createEvalDataset,
  getEvalDatasetQueries,
  listEvalDatasets,
  listEvalRuns,
  runEval,
} from '@/api/ragEval';

const { Title, Text } = Typography;
const { TextArea } = Input;
const { Option } = Select;

const STRATEGIES = ['dense', 'dense_rerank', 'hybrid'];
const K_VALUES = [1, 3, 5, 10];

interface EvalMetrics {
  strategy: string;
  recall_at_k: Record<string, number>;
  precision_at_k: Record<string, number>;
  ndcg_at_k: Record<string, number>;
  mrr: number;
  mean_latency_ms: number;
  query_count: number;
}

interface EvalRun {
  id: number;
  dataset_id: number;
  name: string;
  strategies: string[];
  k_values: number[];
  metrics: EvalMetrics[];
  status: string;
  error_message?: string;
  created_at: string;
}

export default function RAGEval() {
  const [datasets, setDatasets] = useState<any[]>([]);
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [loading, setLoading] = useState(false);
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [selectedDataset, setSelectedDataset] = useState<any>(null);
  const [selectedRun, setSelectedRun] = useState<EvalRun | null>(null);
  const [form] = Form.useForm();
  const [runForm] = Form.useForm();
  const [createFormDirty, setCreateFormDirty] = useState(false);
  const [runFormDirty, setRunFormDirty] = useState(false);
  useUnsavedChanges((createModalOpen && createFormDirty) || runFormDirty);

  const fetchDatasets = async () => {
    try {
      const res = await listEvalDatasets({ limit: 100 });
      setDatasets(res.items || []);
    } catch {
      // ignore
    }
  };

  const fetchRuns = async () => {
    try {
      const res = await listEvalRuns({ limit: 100 });
      setRuns(res.items || []);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    fetchDatasets();
    fetchRuns();
  }, []);

  const handleCreate = async (values: any) => {
    try {
      const queries = JSON.parse(values.queriesJson);
      await createEvalDataset({
        name: values.name,
        description: values.description,
        document_ids: values.document_ids.split(',').map((s: string) => parseInt(s.trim())).filter(Boolean),
        queries,
      });
      message.success('数据集创建成功');
      setCreateModalOpen(false);
      setCreateFormDirty(false);
      form.resetFields();
      fetchDatasets();
    } catch (e: any) {
      message.error('创建失败：' + (e.message || '请检查 JSON 格式'));
    }
  };

  const handleRun = async (values: any) => {
    if (!selectedDataset) {
      message.warning('请先选择数据集');
      return;
    }
    setLoading(true);
    try {
      const res = await runEval(selectedDataset.id, {
        strategies: values.strategies,
        k_values: values.k_values,
      });
      message.success('评估完成');
      setSelectedRun(res);
      setRunFormDirty(false);
      fetchRuns();
    } catch (e: any) {
      message.error('评估失败：' + (e.message || '未知错误'));
    } finally {
      setLoading(false);
    }
  };

  const openCreateModal = () => {
    setCreateFormDirty(false);
    form.resetFields();
    setCreateModalOpen(true);
  };

  const requestCloseCreateModal = async () => {
    if (createFormDirty && !(await confirmDiscardChanges('当前评测数据集内容将被清空。'))) return;
    setCreateModalOpen(false);
    setCreateFormDirty(false);
    form.resetFields();
  };

  const chartData = useMemo(() => {
    if (!selectedRun || !selectedRun.metrics.length) return [];
    const kValues = selectedRun.k_values.length ? selectedRun.k_values : K_VALUES;
    return kValues.map((k) => {
      const row: any = { k: `K=${k}` };
      selectedRun.metrics.forEach((m) => {
        row[`${m.strategy}_ndcg`] = m.ndcg_at_k[String(k)] || 0;
      });
      return row;
    });
  }, [selectedRun]);

  const metricColumns = [
    { title: '策略', dataIndex: 'strategy', key: 'strategy', render: (s: string) => <Tag color="blue">{s}</Tag> },
    { title: 'MRR', dataIndex: 'mrr', key: 'mrr', render: (v: number) => v.toFixed(3) },
    { title: '平均延迟 (ms)', dataIndex: 'mean_latency_ms', key: 'latency', render: (v: number) => v.toFixed(1) },
    { title: 'Query 数', dataIndex: 'query_count', key: 'query_count' },
  ];

  return (
    <div>
      <PageHeader title="RAG 评估" subtitle="评测不同检索策略的 Recall、Precision、NDCG、MRR" />

      <Tabs defaultActiveKey="datasets">
        <Tabs.TabPane tab="数据集" key="datasets">
          <Card
            title="评测数据集"
            extra={
              <Button type="primary" onClick={openCreateModal}>
                新建数据集
              </Button>
            }
          >
            <Table
              rowKey="id"
              dataSource={datasets}
              columns={[
                { title: '名称', dataIndex: 'name', key: 'name' },
                { title: 'Query 数', dataIndex: 'query_count', key: 'query_count' },
                { title: '版本', dataIndex: 'version', key: 'version' },
                {
                  title: '操作',
                  key: 'action',
                  render: (_: any, record: any) => (
                    <Button
                      size="small"
                      onClick={async () => {
                        setSelectedDataset(record);
                        try {
                          const queries = await getEvalDatasetQueries(record.id);
                          message.info(`已加载 ${queries.length} 个 query`);
                        } catch {
                          // ignore
                        }
                      }}
                    >
                      选择
                    </Button>
                  ),
                },
              ]}
            />
          </Card>
        </Tabs.TabPane>

        <Tabs.TabPane tab="运行评估" key="run">
          <Card title="选择策略并运行">
            {selectedDataset ? (
              <Form form={runForm} layout="vertical" onFinish={handleRun} onValuesChange={() => setRunFormDirty(true)} initialValues={{ strategies: ['dense'], k_values: [1, 3, 5, 10] }}>
                <Text type="secondary" style={{ display: 'block', marginBottom: 16 }}>
                  当前数据集：<Tag>{selectedDataset.name}</Tag>（{selectedDataset.query_count} queries）
                </Text>
                <Form.Item name="strategies" label="检索策略" rules={[{ required: true }]}>
                  <Select mode="multiple" placeholder="选择策略">
                    {STRATEGIES.map((s) => (
                      <Option key={s} value={s}>
                        {s}
                      </Option>
                    ))}
                  </Select>
                </Form.Item>
                <Form.Item name="k_values" label="K 值" rules={[{ required: true }]}>
                  <Select mode="multiple" placeholder="选择 K 值" options={K_VALUES.map((k) => ({ label: `K=${k}`, value: k }))} />
                </Form.Item>
                <Form.Item>
                  <Button type="primary" htmlType="submit" icon={<PlayCircleOutlined />} loading={loading}>
                    运行评估
                  </Button>
                </Form.Item>
              </Form>
            ) : (
              <Text type="secondary">请先在「数据集」标签页选择一个数据集。</Text>
            )}
          </Card>

          {selectedRun && (
            <Card title="评估结果" style={{ marginTop: 24 }}>
              <Table
                rowKey="strategy"
                dataSource={selectedRun.metrics}
                columns={metricColumns}
                pagination={false}
              />
              <div style={{ marginTop: 24 }}>
                <Title level={5}>NDCG@K 对比</Title>
                <div style={{ width: '100%', height: 320 }}>
                  <ResponsiveContainer>
                    <BarChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="k" />
                      <YAxis domain={[0, 1]} />
                      <Tooltip />
                      <Legend />
                      {selectedRun.metrics.map((m) => (
                        <Bar
                          key={m.strategy}
                          dataKey={`${m.strategy}_ndcg`}
                          name={m.strategy}
                          fill={`hsl(${Math.random() * 360}, 70%, 60%)`}
                        />
                      ))}
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </Card>
          )}
        </Tabs.TabPane>

        <Tabs.TabPane tab="历史记录" key="history">
          <Card title="评估历史">
            <Table
              rowKey="id"
              dataSource={runs}
              columns={[
                { title: 'ID', dataIndex: 'id', key: 'id' },
                { title: '名称', dataIndex: 'name', key: 'name' },
                { title: '策略', dataIndex: 'strategies', key: 'strategies', render: (s: string[]) => s.map((x) => <Tag key={x}>{x}</Tag>) },
                { title: '状态', dataIndex: 'status', key: 'status', render: (s: string) => <Tag color={s === 'completed' ? 'success' : 'error'}>{s}</Tag> },
                { title: '时间', dataIndex: 'created_at', key: 'created_at' },
                {
                  title: '操作',
                  key: 'action',
                  render: (_: any, record: EvalRun) => (
                    <Button size="small" onClick={() => setSelectedRun(record)}>
                      查看
                    </Button>
                  ),
                },
              ]}
            />
          </Card>
        </Tabs.TabPane>
      </Tabs>

      <Modal
        title="新建评测数据集"
        open={createModalOpen}
        onCancel={requestCloseCreateModal}
        footer={null}
      >
        <Form form={form} layout="vertical" onFinish={handleCreate} onValuesChange={() => setCreateFormDirty(true)}>
          <Form.Item name="name" label="名称" rules={[{ required: true }]}>
            <Input placeholder="例如：登录模块 RAG 评测" />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input placeholder="数据集用途描述" />
          </Form.Item>
          <Form.Item name="document_ids" label="关联文档 IDs（逗号分隔）">
            <Input placeholder="1,2,3" />
          </Form.Item>
          <Form.Item
            name="queriesJson"
            label="Query JSON"
            rules={[{ required: true }]}
            extra="格式：[{ query: string, relevant_chunks: [{ chunk_id?: string, content_substring?: string }] }]"
          >
            <TextArea rows={10} placeholder='[{"query": "...", "relevant_chunks": [{"chunk_id": "1_0"}]}]' />
          </Form.Item>
          <Form.Item>
            <Button type="primary" htmlType="submit">
              创建
            </Button>
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
