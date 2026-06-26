import { useEffect, useState } from 'react';
import {
  Row, Col, Card, List, Empty, Spin,
} from 'antd';
import {
  FileTextOutlined,
  MessageOutlined,
  UserOutlined,
  CheckCircleOutlined,
  BookOutlined,
  SafetyCertificateOutlined,
} from '@ant-design/icons';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer,
  PieChart, Pie, Cell,
} from 'recharts';
import { getDashboardStats } from '@/api/dashboard';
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

// 文档分布饼图调色板（按分类索引取色）
const PIE_COLORS = ['#2563eb', '#22c55e', '#f59e0b', '#8b5cf6', '#13c2c2', '#ef4444', '#ec4899', '#14b8a6'];

export default function Dashboard() {
  const [stats, setStats] = useState({
    documents: 0,
    users: 0,
    chats: 0,
    completedDocs: 0,
    outlines: 0,
    completedOutlines: 0,
    publicRules: 0,
  });
  const [recentDocs, setRecentDocs] = useState<any[]>([]);
  const [recentRules, setRecentRules] = useState<any[]>([]);
  const [docDistribution, setDocDistribution] = useState<any[]>([]);
  const [trend, setTrend] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function fetchStats() {
      try {
        const data = await getDashboardStats();
        setStats({
          documents: data.documents?.total || 0,
          users: data.users?.total || 0,
          chats: data.chats?.total || 0,
          completedDocs: data.documents?.completed || 0,
          outlines: data.outlines?.total || 0,
          completedOutlines: data.outlines?.completed || 0,
          publicRules: data.rules?.public_total || 0,
        });
        setRecentDocs(data.recent_docs || []);
        setRecentRules(data.recent_rules || []);
        setDocDistribution(data.doc_distribution || []);
        setTrend(data.trend || []);
      } finally {
        setLoading(false);
      }
    }
    fetchStats();
  }, []);

  if (loading) {
    return <Spin size="large" style={{ display: 'block', marginTop: 100 }} />;
  }

  const formattedTrend = trend.map((item: any) => ({
    ...item,
    label: item.date ? item.date.slice(5) : '',
  }));

  const hasTrendData = formattedTrend.some((d) => d.chats > 0 || d.docs > 0 || d.testcases > 0);
  const hasDocDistribution = docDistribution.length > 0 && docDistribution.some((d) => d.count > 0);

  const cardStyle: React.CSSProperties = {
    borderRadius: 12,
    boxShadow: '0 1px 2px rgba(0, 0, 0, 0.04), 0 4px 12px rgba(0, 0, 0, 0.04)',
  };

  return (
    <div>
      <PageHeader title="系统看板" subtitle="数据概览与使用趋势" />

      {/* 统计卡片 */}
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <StatCard title="文档总数" value={stats.documents} icon={<FileTextOutlined />} color={CHART_COLORS.documents} />
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <StatCard title="已索引文档" value={stats.completedDocs} icon={<CheckCircleOutlined />} color={CHART_COLORS.completed} />
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <StatCard title="用户总数" value={stats.users} icon={<UserOutlined />} color="#8b5cf6" />
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <StatCard title="对话次数" value={stats.chats} icon={<MessageOutlined />} color={CHART_COLORS.chats} />
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} sm={12} lg={8}>
          <StatCard title="测试大纲总数" value={stats.outlines} icon={<BookOutlined />} color="#f59e0b" />
        </Col>
        <Col xs={24} sm={12} lg={8}>
          <StatCard title="已生成用例" value={stats.completedOutlines} icon={<CheckCircleOutlined />} color={CHART_COLORS.completed} />
        </Col>
        <Col xs={24} sm={12} lg={8}>
          <StatCard title="公开规则数" value={stats.publicRules} icon={<SafetyCertificateOutlined />} color="#f59e0b" />
        </Col>
      </Row>

      {/* 图表区 */}
      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} lg={16}>
          <Card title="近 7 天使用趋势" bordered={false} style={cardStyle}>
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
                    dataKey="docs"
                    name="新增文档"
                    stroke={CHART_COLORS.documents}
                    strokeWidth={2}
                    dot={{ r: 3, strokeWidth: 2 }}
                    activeDot={{ r: 5 }}
                  />
                  <Line
                    type="monotone"
                    dataKey="chats"
                    name="对话次数"
                    stroke={CHART_COLORS.chats}
                    strokeWidth={2}
                    dot={{ r: 3, strokeWidth: 2 }}
                    activeDot={{ r: 5 }}
                  />
                  <Line
                    type="monotone"
                    dataKey="testcases"
                    name="生成用例"
                    stroke={CHART_COLORS.testcases}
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
        <Col xs={24} lg={8}>
          <Card title="文档分布" bordered={false} style={cardStyle}>
            {hasDocDistribution ? (
              <ResponsiveContainer width="100%" height={320}>
                <PieChart>
                  <Pie
                    data={docDistribution}
                    dataKey="count"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    outerRadius={100}
                    label
                  >
                    {docDistribution.map((entry: any, index: number) => (
                      <Cell key={entry.name} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            ) : (
              <div style={{ height: 320, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <Empty description="暂无文档分布数据" />
              </div>
            )}
          </Card>
        </Col>
      </Row>

      {/* 最近列表 */}
      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} lg={12}>
          <Card title="最近上传的文档" bordered={false} style={cardStyle}>
            <List
              dataSource={recentDocs}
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
        <Col xs={24} lg={12}>
          <Card title="最近公开规则" bordered={false} style={cardStyle}>
            <List
              dataSource={recentRules}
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
    </div>
  );
}
