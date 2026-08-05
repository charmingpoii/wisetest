import { useEffect, useState } from 'react';
import { Alert, Col, Empty, List, Row, Skeleton, Tabs } from 'antd';
import {
  CheckCircleOutlined,
  FileDoneOutlined,
  FileTextOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { getDashboardRagStats, getDashboardTestCaseStats } from '@/api/dashboard';
import ContentPanel from '@/components/ContentPanel';
import PageHeader from '@/components/PageHeader';
import StatCard from '@/components/StatCard';
import StatusTag from '@/components/StatusTag';
import './index.css';

const CHART_COLORS = {
  primary: '#2563eb',
  secondary: '#16875b',
  warning: '#b7791f',
  error: '#d92d20',
};

interface GlobalStats {
  documents: number;
  completedDocs: number;
  users: number;
  chats: number;
  categories: number;
  outlines: number;
  completedOutlines: number;
  publicRules: number;
  publicSkills: number;
  adoptionRate: number;
  totalCases: number;
  sceneCoverageRate: number;
  testcaseDownloadRate: number;
}

interface RagStats {
  docDistribution: any[];
  recentDocs: any[];
}

interface TestCaseStats {
  sceneCoverage: { covered: number; uncovered: number };
  trend: any[];
  recentRules: any[];
  recentSkills: any[];
}

const initialGlobalStats: GlobalStats = {
  documents: 0,
  completedDocs: 0,
  users: 0,
  chats: 0,
  categories: 0,
  outlines: 0,
  completedOutlines: 0,
  publicRules: 0,
  publicSkills: 0,
  adoptionRate: 0,
  totalCases: 0,
  sceneCoverageRate: 0,
  testcaseDownloadRate: 0,
};

function EmptyChart({ description, height = 320 }: { description: string; height?: number }) {
  return (
    <div className="dashboard-empty-chart" style={{ height }}>
      <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={description} />
    </div>
  );
}

function ActivityList({ data, emptyText }: { data: any[]; emptyText: string }) {
  return (
    <List
      className="dashboard-activity-list"
      dataSource={data}
      locale={{ emptyText }}
      renderItem={(item) => (
        <List.Item>
          <List.Item.Meta
            title={item.original_name || item.name}
            description={
              <div className="dashboard-activity-meta">
                <StatusTag status={item.status || item.visibility} />
                <span>{new Date(item.created_at).toLocaleString()}</span>
              </div>
            }
          />
        </List.Item>
      )}
    />
  );
}

export default function Dashboard() {
  const [globalStats, setGlobalStats] = useState<GlobalStats>(initialGlobalStats);
  const [ragStats, setRagStats] = useState<RagStats>({ docDistribution: [], recentDocs: [] });
  const [testCaseStats, setTestCaseStats] = useState<TestCaseStats>({
    sceneCoverage: { covered: 0, uncovered: 0 },
    trend: [],
    recentRules: [],
    recentSkills: [],
  });
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);

  useEffect(() => {
    async function fetchStats() {
      setLoadError(false);
      try {
        const [ragData, testcaseData] = await Promise.all([
          getDashboardRagStats(),
          getDashboardTestCaseStats(),
        ]);

        setGlobalStats({
          documents: ragData.documents?.total || 0,
          completedDocs: ragData.documents?.completed || 0,
          users: ragData.users?.total || 0,
          chats: ragData.chats?.total || 0,
          categories: ragData.categories?.total || 0,
          outlines: testcaseData.outlines?.total || 0,
          completedOutlines: testcaseData.outlines?.completed || 0,
          publicRules: testcaseData.rules?.public_total || 0,
          publicSkills: testcaseData.skills?.public_total || 0,
          adoptionRate: testcaseData.quality?.adoption_rate || 0,
          totalCases: testcaseData.quality?.total_cases || 0,
          sceneCoverageRate: testcaseData.quality?.scene_coverage_rate || 0,
          testcaseDownloadRate: testcaseData.quality?.testcase_download_rate || 0,
        });
        setRagStats({
          docDistribution: ragData.doc_distribution || [],
          recentDocs: ragData.recent_docs || [],
        });
        setTestCaseStats({
          sceneCoverage: testcaseData.scene_coverage || { covered: 0, uncovered: 0 },
          trend: testcaseData.trend || [],
          recentRules: testcaseData.recent_rules || [],
          recentSkills: testcaseData.recent_skills || [],
        });
      } catch {
        setLoadError(true);
      } finally {
        setLoading(false);
      }
    }
    void fetchStats();
  }, []);

  if (loading) {
    return (
      <div className="dashboard-page" aria-label="正在加载看板">
        <PageHeader title="系统看板" subtitle="数据概览与使用趋势" />
        <Skeleton active paragraph={{ rows: 14 }} />
      </div>
    );
  }

  const formattedTrend = testCaseStats.trend.map((item: any) => ({
    ...item,
    label: item.date ? item.date.slice(5) : '',
  }));
  const hasTrendData = formattedTrend.some((item) => item.testcases > 0 || item.adopted > 0);
  const hasDocDistribution = ragStats.docDistribution.some((item) => item.count > 0);
  const hasSceneCoverage = testCaseStats.sceneCoverage.covered > 0 || testCaseStats.sceneCoverage.uncovered > 0;
  const sceneCoverageData = [
    { name: '已覆盖', value: testCaseStats.sceneCoverage.covered },
    { name: '未覆盖', value: testCaseStats.sceneCoverage.uncovered },
  ];

  const summaryItems = [
    ['测试大纲', globalStats.outlines],
    ['已生成大纲', globalStats.completedOutlines],
    ['公开规则', globalStats.publicRules],
    ['公开技能', globalStats.publicSkills],
    ['用例采纳率', `${(globalStats.adoptionRate * 100).toFixed(1)}%`],
    ['用例下载率', `${(globalStats.testcaseDownloadRate * 100).toFixed(1)}%`],
  ];

  const tabItems = [
    {
      key: 'rag',
      label: '知识库',
      children: (
        <div className="dashboard-tab-content">
          <div className="dashboard-inline-summary dashboard-inline-summary-compact">
            <div><span>用户总数</span><strong>{globalStats.users}</strong></div>
            <div><span>知识库对话</span><strong>{globalStats.chats}</strong></div>
            <div><span>文档目录</span><strong>{globalStats.categories}</strong></div>
            <div><span>可用原文档</span><strong>{globalStats.completedDocs}</strong></div>
          </div>
          <Row gutter={[16, 16]}>
            <Col span={16}>
              <ContentPanel title="文档分类分布">
                {hasDocDistribution ? (
                  <ResponsiveContainer width="100%" height={340}>
                    <BarChart layout="vertical" data={ragStats.docDistribution} margin={{ top: 8, right: 24, bottom: 8, left: 12 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e9edf2" horizontal={false} />
                      <XAxis type="number" tick={{ fontSize: 12 }} allowDecimals={false} axisLine={false} tickLine={false} />
                      <YAxis dataKey="name" type="category" width={112} tick={{ fontSize: 12 }} axisLine={false} tickLine={false} />
                      <Tooltip />
                      <Bar dataKey="count" name="文档数" fill={CHART_COLORS.primary} radius={[0, 4, 4, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : <EmptyChart description="暂无文档分布数据" height={340} />}
              </ContentPanel>
            </Col>
            <Col span={8}>
              <ContentPanel title="最近上传">
                <ActivityList data={ragStats.recentDocs} emptyText="暂无最近上传文档" />
              </ContentPanel>
            </Col>
          </Row>
        </div>
      ),
    },
    {
      key: 'testcase',
      label: '慧测中心',
      children: (
        <div className="dashboard-tab-content">
          <div className="dashboard-inline-summary">
            {summaryItems.map(([label, value]) => (
              <div key={label}><span>{label}</span><strong>{value}</strong></div>
            ))}
          </div>
          <Row gutter={[16, 16]}>
            <Col span={14}>
              <ContentPanel title="近 7 天生成与采纳趋势">
                {hasTrendData ? (
                  <ResponsiveContainer width="100%" height={300}>
                    <LineChart data={formattedTrend} margin={{ top: 8, right: 16, bottom: 0, left: -12 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e9edf2" vertical={false} />
                      <XAxis dataKey="label" tick={{ fontSize: 12 }} axisLine={false} tickLine={false} />
                      <YAxis tick={{ fontSize: 12 }} axisLine={false} tickLine={false} allowDecimals={false} />
                      <Tooltip />
                      <Legend />
                      <Line type="monotone" dataKey="testcases" name="生成用例" stroke={CHART_COLORS.primary} strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
                      <Line type="monotone" dataKey="adopted" name="已采纳用例" stroke={CHART_COLORS.secondary} strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
                    </LineChart>
                  </ResponsiveContainer>
                ) : <EmptyChart description="近 7 天暂无使用数据" height={300} />}
              </ContentPanel>
            </Col>
            <Col span={10}>
              <ContentPanel title="测试点覆盖分布">
                {hasSceneCoverage ? (
                  <ResponsiveContainer width="100%" height={300}>
                    <PieChart>
                      <Pie data={sceneCoverageData} dataKey="value" nameKey="name" cx="50%" cy="48%" innerRadius={58} outerRadius={92} paddingAngle={2}>
                        <Cell fill={CHART_COLORS.secondary} />
                        <Cell fill="#d0d7e2" />
                      </Pie>
                      <Tooltip />
                      <Legend />
                    </PieChart>
                  </ResponsiveContainer>
                ) : <EmptyChart description="暂无测试点覆盖数据" height={300} />}
              </ContentPanel>
            </Col>
            <Col span={12}>
              <ContentPanel title="最近公开规则">
                <ActivityList data={testCaseStats.recentRules} emptyText="暂无最近公开规则" />
              </ContentPanel>
            </Col>
            <Col span={12}>
              <ContentPanel title="最近公开技能">
                <ActivityList data={testCaseStats.recentSkills} emptyText="暂无最近公开技能" />
              </ContentPanel>
            </Col>
          </Row>
        </div>
      ),
    },
  ];

  return (
    <div className="dashboard-page">
      <PageHeader title="系统看板" subtitle="关注知识资产、用例产出与质量趋势" />
      {loadError && <Alert type="error" showIcon message="看板数据加载失败" description="请刷新页面后重试。" />}
      <Row gutter={[16, 16]} className="dashboard-primary-stats">
        <Col span={6}><StatCard title="文档总数" value={globalStats.documents} icon={<FileTextOutlined />} /></Col>
        <Col span={6}><StatCard title="已索引文档" value={globalStats.completedDocs} icon={<CheckCircleOutlined />} color={CHART_COLORS.secondary} /></Col>
        <Col span={6}><StatCard title="用例生成总数" value={globalStats.totalCases} icon={<FileDoneOutlined />} /></Col>
        <Col span={6}><StatCard title="测试点覆盖率" value={`${(globalStats.sceneCoverageRate * 100).toFixed(1)}%`} icon={<ThunderboltOutlined />} color={CHART_COLORS.warning} /></Col>
      </Row>
      <Tabs className="dashboard-tabs" defaultActiveKey="rag" items={tabItems} />
    </div>
  );
}
