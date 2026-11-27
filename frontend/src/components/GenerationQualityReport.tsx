import { Alert, Button, Collapse, Space, Table, Tag, Typography } from 'antd';
import type { GenerationRun } from '@/api/testcase';

interface QualityRow {
  scene_index: number;
  scene: string;
  source_quote: string | null;
  case_indices: number[];
  review_status: string;
  missing_items: string[];
  questions: string[];
}
interface QualityReport {
  scene_count: number;
  covered_scene_count: number;
  review_passed_scene_count: number;
  matrix: QualityRow[];
  requirement_count?: number;
  covered_requirement_count?: number;
  requirements?: { id: string; requirement: string; source_quote: string; start: number; end: number; kind: string; scene_indices: number[]; case_indices: number[]; coverage_status: string; questions: string[] }[];
}
export default function GenerationQualityReport({ run }: { run: GenerationRun }) {
  const report = run.count_diagnostics?.quality_report as QualityReport | undefined;
  if (!report) return null;
  const download = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify({ run_id: run.run_id, model: run.effective_config?.model, report }, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a');
    link.href = url; link.download = `quality-report-${run.run_id}.json`; link.click();
    URL.revokeObjectURL(url);
  };
  return <Collapse items={[{ key: 'quality', label: `质量报告 · 已覆盖 ${report.covered_scene_count}/${report.scene_count} 个测试点 · 机器评审通过 ${report.review_passed_scene_count} 个`, children: <Space direction="vertical" style={{ width: '100%' }}>
    <Alert type="info" showIcon message="需要人工确认完整需求覆盖与业务预期" description="原文需求项独立拆解并保留精确引用与字符位置；未识别的原文片段列为待核对。覆盖证据仅计入通过评审且保留的用例，机器核对仍需人工确认。" />
    <Button onClick={download}>下载质量报告</Button>
    {report.requirements && <>
      <Typography.Text strong>原文需求核对 · 机器证据覆盖 {report.covered_requirement_count}/{report.requirement_count}</Typography.Text>
      <Table size="small" rowKey="id" pagination={{ pageSize: 8 }} dataSource={report.requirements} scroll={{ x: 750 }} columns={[
        { title: '需求 ID', dataIndex: 'id', width: 85 },
        { title: '需求项', dataIndex: 'requirement' },
        { title: '原句与位置', render: (_, row) => <span>{row.source_quote}<br /><Typography.Text type="secondary">字符 {row.start}–{row.end}</Typography.Text></span> },
        { title: '证据用例序号', render: (_, row) => row.case_indices.map((i) => i + 1).join('、') || '无通过评审的证据' },
        { title: '状态', render: (_, row) => <Tag color={row.coverage_status === 'covered' ? 'success' : row.kind === 'context' ? 'default' : 'warning'}>{row.coverage_status === 'covered' ? '机器已核对' : row.kind === 'context' ? '背景资料' : '待核对'}</Tag> },
        { title: '待确认', render: (_, row) => row.questions.join('；') || '—' },
      ]} />
    </>}
    <Table<QualityRow> size="small" rowKey="scene_index" pagination={false} dataSource={report.matrix} scroll={{ x: 650 }} columns={[
      { title: '测试点', dataIndex: 'scene' },
      { title: '原文依据', render: (_, row) => row.source_quote || <Typography.Text type="warning">需人工溯源</Typography.Text> },
      { title: '生成用例序号', render: (_, row) => row.case_indices.map((index) => index + 1).join('、') || '未覆盖' },
      { title: '机器评审', render: (_, row) => <Tag color={row.review_status === 'passed' ? 'success' : 'warning'}>{row.review_status === 'passed' ? '通过' : '待处理'}</Tag> },
      { title: '缺口与待确认问题', render: (_, row) => [...row.missing_items, ...row.questions].join('；') || '未检出' },
    ]} />
  </Space> }]} />;
}
