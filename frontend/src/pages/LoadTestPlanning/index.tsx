import { Button, Tag, Typography } from 'antd';
import { BarChartOutlined, FileTextOutlined, SafetyCertificateOutlined, ThunderboltOutlined } from '@ant-design/icons';

import PageHeader from '@/components/PageHeader';
import { automationAdapters } from '@/lib/automationAdapters';

import './index.css';

const adapters = [
  { name: 'k6', source: 'JavaScript / TypeScript', status: '协议已预留', detail: '阶段、虚拟用户、阈值与趋势指标' },
  { name: 'Locust', source: 'Python 项目', status: '协议已预留', detail: '用户行为、权重、并发与分布式节点' },
  { name: 'JMeter', source: 'JMX 测试计划', status: '协议已预留', detail: '线程组、断言、监听器与结果工件' },
];

export default function LoadTestPlanning() {
  const loadAdapter = automationAdapters.load;
  return (
    <div className="load-test-page">
      <PageHeader title="压力测试" subtitle="作为自动化测试的独立能力接入，不与 UI 自动化或 pytest 执行器混用" />
      <section className="load-planning-band">
        <div className="load-planning-copy">
          <Tag icon={<ThunderboltOutlined />}>规划中</Tag>
          <Typography.Title level={3}>压测资产与执行协议已预留</Typography.Title>
          <Typography.Paragraph type="secondary">
            后续将沿用资产、不可变版本、环境、AI 生成和执行证据模型，并为并发阶段、阈值、趋势指标及分布式执行提供独立运行器。
          </Typography.Paragraph>
          <div className="load-adapter-contract">
            <span>资产协议 <b>{loadAdapter.sourceTypes.join(' / ')}</b></span>
            <span>校验器 <b>{loadAdapter.validator}</b></span>
            <span>执行器 <b>{loadAdapter.executor}</b></span>
            <span>结果模型 <b>{loadAdapter.resultModel}</b></span>
          </div>
          <Button disabled icon={<ThunderboltOutlined />}>新建压力测试</Button>
        </div>
        <div className="load-planning-metrics" aria-label="压力测试规划能力">
          <span><FileTextOutlined /><b>资产</b><small>脚本、版本、数据集</small></span>
          <span><SafetyCertificateOutlined /><b>治理</b><small>校验、审批、阈值</small></span>
          <span><BarChartOutlined /><b>结果</b><small>P95、吞吐、错误率</small></span>
        </div>
      </section>
      <section className="load-adapter-table">
        <header><span>执行器</span><span>资产类型</span><span>接入状态</span><span>规划能力</span></header>
        {adapters.map((adapter) => <div key={adapter.name}><strong>{adapter.name}</strong><span>{adapter.source}</span><Tag>{adapter.status}</Tag><span>{adapter.detail}</span></div>)}
      </section>
    </div>
  );
}
