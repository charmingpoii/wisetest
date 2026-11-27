import { useEffect, useState } from 'react';
import { Alert, Button, Card, Form, InputNumber, Select, Space, Table, Tag, Typography } from 'antd';
import { ThunderboltOutlined } from '@ant-design/icons';

import PageHeader from '@/components/PageHeader';
import { checkPostmanMcp, getAutomationMcpSettings, runK6HealthSmoke, runK6LoadCheck, getK6LoadHistory } from '@/api/automationMcp';
import type { AutomationMcpSettings, HealthSmokeResult, LoadParameters, LoadResult } from '@/api/automationMcp';

import './index.css';

export default function LoadTestPlanning() {
  const [settings, setSettings] = useState<AutomationMcpSettings>();
  const [settingsError, setSettingsError] = useState(false);
  const [checkingPostman, setCheckingPostman] = useState(false);
  const [postmanToolCount, setPostmanToolCount] = useState<number>();
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<HealthSmokeResult>();
  const [loadRunning, setLoadRunning] = useState(false);
  const [loadResult, setLoadResult] = useState<LoadResult>();
  const [history, setHistory] = useState<LoadResult[]>([]);
  const [form] = Form.useForm<LoadParameters>();

  const loadHistory = () => getK6LoadHistory().then((value) => setHistory(value.items)).catch(() => {});
  const runLoad = async (values: LoadParameters) => {
    setLoadRunning(true);
    setLoadResult(undefined);
    try { setLoadResult(await runK6LoadCheck(values)); }
    catch { /* Request client displays the error. */ }
    finally { setLoadRunning(false); void loadHistory(); }
  };

  useEffect(() => {
    let current = true;
    getAutomationMcpSettings()
      .then((value) => { if (current) { setSettings(value); if (value.load_targets.length) form.setFieldValue('target_id', value.load_targets[0].id); if (value.can_check) void loadHistory(); } })
      .catch(() => { if (current) setSettingsError(true); });
    return () => { current = false; };
  }, []);

  const run = async () => {
    setRunning(true);
    setResult(undefined);
    try {
      setResult(await runK6HealthSmoke());
    } catch {
      // The request client shows the server's error.
    } finally {
      setRunning(false);
    }
  };

  const checkPostman = async () => {
    setCheckingPostman(true);
    setPostmanToolCount(undefined);
    try {
      setPostmanToolCount((await checkPostmanMcp()).tool_count);
    } catch {
      // The request client shows the server's error.
    } finally {
      setCheckingPostman(false);
    }
  };

  return (
    <div className="load-test-page">
      <PageHeader title="压力测试" subtitle="配置并发请求与通过阈值，查看性能指标和运行记录" />
      {settingsError && <Alert type="error" showIcon message="无法读取自动化工具状态" />}
      <Card title="并发负载测试" className="load-config">
        <Form form={form} layout="vertical" initialValues={{ vus: 2, iterations: 20, p95_ms: 1000, error_rate_percent: 0 }} onFinish={(values) => void runLoad(values)}>
          <Form.Item name="target_id" label="测试目标" rules={[{ required: true }]}><Select options={settings?.load_targets.map((target) => ({ value: target.id, label: target.name }))} /></Form.Item>
          <div className="load-parameters">
            <Form.Item name="vus" label="虚拟用户数" rules={[{ required: true }]}><InputNumber min={1} max={10} precision={0} /></Form.Item>
            <Form.Item name="iterations" label="请求总数" dependencies={['vus']} rules={[{ required: true }, ({ getFieldValue }) => ({ validator: (_, value) => value >= getFieldValue('vus') ? Promise.resolve() : Promise.reject(new Error('请求总数不能少于虚拟用户数')) })]}><InputNumber min={1} max={1000} precision={0} /></Form.Item>
            <Form.Item name="p95_ms" label="P95 上限（毫秒）" rules={[{ required: true }]}><InputNumber min={1} max={10000} precision={0} /></Form.Item>
            <Form.Item name="error_rate_percent" label="允许错误率（%）" rules={[{ required: true }]}><InputNumber min={0} max={20} /></Form.Item>
          </div>
          <Typography.Paragraph type="secondary">最长运行 30 秒，未完成指定请求量也视为未通过。目标由部署管理员配置；平台健康接口的结果仅反映该接口。</Typography.Paragraph>
          <Button type="primary" htmlType="submit" disabled={!settings?.k6_configured || !settings.can_check || running} loading={loadRunning}>运行并发测试</Button>
        </Form>
        {loadResult && <Alert className="load-result" type={loadResult.passed ? 'success' : 'warning'} showIcon message={loadResult.passed ? '并发测试通过' : '并发测试未通过'} description={`请求 ${loadResult.metrics?.requests ?? 0} / ${loadResult.parameters.iterations} · P95 ${(loadResult.metrics?.p95_ms ?? 0).toFixed(2)} 毫秒 · 错误率 ${((loadResult.metrics?.error_rate ?? 1) * 100).toFixed(2)}%`} />}
      </Card>
      <Card
        title="平台健康检查"
        extra={<Tag color={settings?.k6_configured ? 'processing' : 'default'}>{settings ? (settings.k6_configured ? 'k6 已启用' : '服务未启用') : 'Grafana k6'}</Tag>}
      >
        <Space direction="vertical" size="middle" className="load-smoke-content">
          <Typography.Text type="secondary">向平台健康接口发送 3 次请求。通过条件为每次返回 200，且第 95 百分位响应时间低于 1 秒。</Typography.Text>
          {!settings?.can_check && settings && <Typography.Text type="secondary">管理员可运行性能冒烟。</Typography.Text>}
          <Button icon={<ThunderboltOutlined />} disabled={!settings?.k6_configured || !settings.can_check || loadRunning} loading={running} onClick={() => void run()}>运行性能冒烟</Button>
          {result && (
            <>
              <Alert type={result.passed ? 'success' : 'warning'} showIcon message={result.passed ? '性能冒烟通过' : '性能冒烟未通过'} />
              {result.output && <pre className="load-smoke-output" aria-label="k6 运行输出">{result.output}</pre>}
            </>
          )}
        </Space>
      </Card>
      {settings?.can_check && <Card title="负载测试记录" className="load-connections" extra={<Button size="small" onClick={() => void loadHistory()}>刷新</Button>}>
        <Table<LoadResult> size="small" rowKey="id" dataSource={history} pagination={{ pageSize: 5 }} scroll={{ x: 750 }} columns={[
          { title: '运行时间', dataIndex: 'created_at', render: (value) => value ? new Date(value).toLocaleString() : '—' },
          { title: '目标', render: (_, row) => row.target.name },
          { title: '并发 / 总数', render: (_, row) => `${row.parameters.vus} / ${row.parameters.iterations}` },
          { title: 'P95（毫秒）', render: (_, row) => row.metrics?.p95_ms.toFixed(2) ?? '—' },
          { title: '错误率', render: (_, row) => row.metrics ? `${(row.metrics.error_rate * 100).toFixed(2)}%` : '—' },
          { title: '结果', render: (_, row) => <Tag color={row.passed ? 'success' : 'warning'}>{row.passed ? '通过' : row.error || '未通过'}</Tag> },
        ]} />
      </Card>}
      <Card title="自动化连接" className="load-connections">
        <div className="load-connection"><strong>Postman MCP</strong><span>接口工作区连接</span><Space wrap>
          <Tag>{postmanToolCount !== undefined ? `已连接 · ${postmanToolCount} 项工具` : settings ? (settings.postman_configured ? '待检查' : '待配置凭据') : '读取中'}</Tag>
          {settings?.can_check && <Button size="small" loading={checkingPostman} disabled={!settings.postman_configured} onClick={() => void checkPostman()}>检查连接</Button>}
        </Space></div>
        <div className="load-connection"><strong>Playwright MCP</strong><span>浏览器探索与页面定位</span><Tag>UI 工作台</Tag></div>
      </Card>
    </div>
  );
}
