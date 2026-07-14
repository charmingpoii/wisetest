import { useEffect, useState } from 'react';
import {
  Row, Col, Card, List, Empty, Spin, Tabs,
} from 'antd';
import {
  FileTextOutlined,
  MessageOutlined,
  UserOutlined,
  CheckCircleOutlined,
  BookOutlined,
  SafetyCertificateOutlined,
  LikeOutlined,
  ThunderboltOutlined,
  DownloadOutlined,
  FileDoneOutlined,
} from '@ant-design/icons';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer,
  PieChart, Pie, Cell,
  BarChart, Bar,
} from 'recharts';
import { getDashboardRagStats, getDashboardTestCaseStats } from '@/api/dashboard';
import PageHeader from '@/components/PageHeader';
import StatCard from '@/components/StatCard';
import StatusTag from '@/components/StatusTag';

// 图表配色（与主题 token 对齐）
const CHART_COLORS: Record<string, string> = {
  documents: '#2563eb',
  chats: '#13c2c2',
  testcases: '#8b5cf6',
  completed: '#22c55e',
  failed: '#ef4444',
  processing: '#2563eb',
  pending: '#f59e0b',
};

const BAR_COLOR = '#2563eb';

const PIE_COLORS = ['#22c55e', '#ef4444'];

interface GlobalStats {
  documents: number;
  completedDocs: number;
  users: number;
  chats: number;
  outlines: number;
  completedOutlines: number;
  publicRules: number;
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
}

export default function Dashboard() {
  const [globalStats, setGlobalStats] = useState<GlobalStats>({
    documents: 0,
    completedDocs: 0,
    users: 0,
    chats: 0,
    outlines: 0,
    completedOutlines: 0,
    publicRules: 0,
    adoptionRate: 0,
    totalCases: 0,
    sceneCoverageRate: 0,
    testcaseDownloadRate: 0,
  });
  const [ragStats, setRagStats] = useState<RagStats>({
    docDistribution: [],
    recentDocs: [],
  });
  const [testCaseStats, setTestCaseStats] = useState<TestCaseStats>({
    sceneCoverage: { covered: 0, uncovered: 0 },
    trend: [],
    recentRules: [],
  });
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function fetchStats() {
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
          outlines: testcaseData.outlines?.total || 0,
          completedOutlines: testcaseData.outlines?.completed || 0,
          publicRules: testcaseData.rules?.public_total || 0,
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
        });
      } finally {
        setLoading(false);
      }
    }
    fetchStats();
  }, []);

  if (loading) {
    return <Spin size="large" style={{ display: 'block', marginTop: 100 }} />;
  }

  const formattedTrend = testCaseStats.trend.map((item: any) => ({
    ...item,
    label: item.date ? item.date.slice(5) : '',
  }));

  const hasTrendData = formattedTrend.some((d) => d.testcases > 0 || d.adopted > 0);
  const hasDocDistribution = ragStats.docDistribution.length > 0 && ragStats.docDistribution.some((d) => d.count > 0);
  const hasSceneCoverage = testCaseStats.sceneCoverage.covered > 0 || testCaseStats.sceneCoverage.uncovered > 0;

  const sceneCoverageData = [
    { name: '已覆盖', value: testCaseStats.sceneCoverage.covered },
    { name: '未覆盖', value: testCaseStats.sceneCoverage.uncovered },
  ];

  const cardStyle: React.CSSProperties = {
    borderRadius: 12,
    boxShadow: '0 1px 2px rgba(0, 0, 0, 0.04), 0 4px 12px rgba(0, 0, 0, 0.04)',
  };

  const tabItems = [
    {
      key: 'rag',
      label: 'RAG 知识库',
      children: (
        <>
          <Row gutter={[16, 16]}>
            <Col xs={24} sm={12} lg={8}>
              <StatCard title="文档总数" value={globalStats.documents} icon={<FileTextOutlined />} color={CHART_COLORS.documents} />
            </Col>
            <Col xs={24} sm={12} lg={8}>
              <StatCard title="已索引文档" value={globalStats.completedDocs} icon={<CheckCircleOutlined />} color={CHART_COLORS.completed} />
            </Col>
            <Col xs={24} sm={12} lg={8}>
              <StatCard title="对话次数" value={globalStats.chats} icon={<MessageOutlined />} color={CHART_COLORS.chats} />
            </Col>
          </Row>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} lg={16}>
              <Card title="文档分类分布" bordered={false} style={cardStyle}>
                {hasDocDistribution ? (
                  <ResponsiveContainer width="100%" height={360}>
                    <BarChart
                      layout="vertical"
                      data={ragStats.docDistribution}
                      margin={{ top: 8, right: 24, bottom: 8, left: 16 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
                      <XAxis type="number" tick={{ fontSize: 12 }} allowDecimals={false} />
                      <YAxis
                        dataKey="name"
                        type="category"
                        width={120}
                        tick={{ fontSize: 12 }}
                        axisLine={{ stroke: '#e8e8e8' }}
                      />
                      <Tooltip />
                      <Bar dataKey="count" fill={BAR_COLOR} radius={[0, 4, 4, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <div style={{ height: 360, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <Empty description="暂无文档分布数据" />
                  </div>
                )}
              </Card>
            </Col>
            <Col xs={24} lg={8}>
              <Card title="最近上传的文档" bordered={false} style={cardStyle}>
                <List
                  dataSource={ragStats.recentDocs}
                  locale={{ emptyText: '暂无最近上传文档' }}
                  renderItem={(item) => (
                    <List.Item>
                      <List.Item.Meta
                        title={item.original_name}
                        description={
                          <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                            <StatusTag status={item.status} />
                            <span style={{ color: '#6b7280', fontSize: 12 }}>{new Date(item.created_at).toLocaleString()}</span>
                          </div>
                        }
                      />
                    </List.Item>
                  )}
                />
              </Card>
            </Col>
          </Row>
        </>
      ),
    },
    {
      key: 'testcase',
      label: '慧测中心',
      children: (
        <>
          <Row gutter={[16, 16]}>
            <Col xs={24} sm={12} lg={6}>
              <StatCard title="用例生成总数" value={globalStats.totalCases} icon={<FileDoneOutlined />} color="#2563eb" />
            </Col>
            <Col xs={24} sm={12} lg={6}>
              <StatCard title="用例采纳率" value={`${(globalStats.adoptionRate * 100).toFixed(1)}%`} icon={<LikeOutlined />} color="#22c55e" />
            </Col>
            <Col xs={24} sm={12} lg={6}>
              <StatCard title="测试点覆盖率" value={`${(globalStats.sceneCoverageRate * 100).toFixed(1)}%`} icon={<ThunderboltOutlined />} color="#f59e0b" />
            </Col>
            <Col xs={24} sm={12} lg={6}>
              <StatCard title="测试用例下载率" value={`${(globalStats.testcaseDownloadRate * 100).toFixed(1)}%`} icon={<DownloadOutlined />} color="#13c2c2" />
            </Col>
          </Row>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} lg={12}>
              <Card title="近 7 天用例生成与采纳趋势" bordered={false} style={cardStyle}>
                {hasTrendData ? (
                  <ResponsiveContainer width="100%" height={320}>
                    <LineChart data={formattedTrend} margin={{ top: 8, right: 16, bottom: 0, left: -16 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
                      <XAxis dataKey="label" tick={{ fontSize: 12 }} axisLine={{ stroke: '#e8e8e8' }} />
                      <YAxis tick={{ fontSize: 12 }} axisLine={false} tickLine={false} allowDecimals={false} />
                      <Tooltip />
                      <Legend />
                      <Line
                        type="monotone"
                        dataKey="testcases"
                        name="生成用例"
                        stroke={CHART_COLORS.testcases}
                        strokeWidth={2}
                        dot={{ r: 3, strokeWidth: 2 }}
                        activeDot={{ r: 5 }}
                      />
                      <Line
                        type="monotone"
                        dataKey="adopted"
                        name="已采纳用例"
                        stroke={CHART_COLORS.completed}
                        strokeWidth={2}
                        dot={{ r: 3, strokeWidth: 2 }}
                        activeDot={{ r: 5 }}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                ) : (
                  <div style={{ height: 320, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <Empty description="近 7 天暂无使用数据" />
                  </div>
                )}
              </Card>
            </Col>
            <Col xs={24} lg={12}>
              <Card title="测试点覆盖分布" bordered={false} style={cardStyle}>
                {hasSceneCoverage ? (
                  <ResponsiveContainer width="100%" height={320}>
                    <PieChart>
                      <Pie
                        data={sceneCoverageData}
                        dataKey="value"
                        nameKey="name"
                        cx="50%"
                        cy="50%"
                        outerRadius={100}
                        label
                      >
                        {sceneCoverageData.map((entry: any, index: number) => (
                          <Cell key={entry.name} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip />
                      <Legend />
                    </PieChart>
                  </ResponsiveContainer>
                ) : (
                  <div style={{ height: 320, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <Empty description="暂无测试点覆盖数据" />
                  </div>
                )}
              </Card>
            </Col>
          </Row>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} lg={12}>
              <Card title="最近公开规则" bordered={false} style={cardStyle}>
                <List
                  dataSource={testCaseStats.recentRules}
                  locale={{ emptyText: '暂无最近公开规则' }}
                  renderItem={(item) => (
                    <List.Item>
                      <List.Item.Meta
                        title={item.name}
                        description={
                          <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                            <StatusTag status={item.visibility} />
                            <span style={{ color: '#6b7280', fontSize: 12 }}>{new Date(item.created_at).toLocaleString()}</span>
                          </div>
                        }
                      />
                    </List.Item>
                  )}
                />
              </Card>
            </Col>
          </Row>
        </>
      ),
    },
  ];

  return (
    <div>
      <PageHeader title="系统看板" subtitle="数据概览与使用趋势" />

      {/* 全局统计卡片 */}
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <StatCard title="文档总数" value={globalStats.documents} icon={<FileTextOutlined />} color={CHART_COLORS.documents} />
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <StatCard title="已索引文档" value={globalStats.completedDocs} icon={<CheckCircleOutlined />} color={CHART_COLORS.completed} />
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <StatCard title="用户总数" value={globalStats.users} icon={<UserOutlined />} color="#8b5cf6" />
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <StatCard title="对话次数" value={globalStats.chats} icon={<MessageOutlined />} color={CHART_COLORS.chats} />
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} sm={12} lg={8}>
          <StatCard title="测试大纲总数" value={globalStats.outlines} icon={<BookOutlined />} color="#f59e0b" />
        </Col>
        <Col xs={24} sm={12} lg={8}>
          <StatCard title="已生成用例" value={globalStats.completedOutlines} icon={<CheckCircleOutlined />} color={CHART_COLORS.completed} />
        </Col>
        <Col xs={24} sm={12} lg={8}>
          <StatCard title="公开规则数" value={globalStats.publicRules} icon={<SafetyCertificateOutlined />} color="#f59e0b" />
        </Col>
      </Row>

      <Card bordered={false} style={{ ...cardStyle, marginTop: 16 }}>
        <Tabs defaultActiveKey="rag" items={tabItems} />
      </Card>
    </div>
  );
}
