import { useEffect, useState } from 'react';
import { Row, Col, Card, Statistic, List, Tag, Spin, Space } from 'antd';
import {
  FileTextOutlined,
  MessageOutlined,
  UserOutlined,
  CheckCircleOutlined,
  BookOutlined,
} from '@ant-design/icons';
import { getDashboardStats } from '@/api/dashboard';

export default function Dashboard() {
  const [stats, setStats] = useState({
    documents: 0,
    users: 0,
    chats: 0,
    completedDocs: 0,
    outlines: 0,
    completedOutlines: 0,
  });
  const [recentDocs, setRecentDocs] = useState<any[]>([]);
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
        });
        setRecentDocs(data.recent_docs || []);
      } finally {
        setLoading(false);
      }
    }
    fetchStats();
  }, []);

  if (loading) return <Spin size="large" style={{ display: 'block', marginTop: 100 }} />;

  return (
    <div>
      <h2 style={{ marginBottom: 24 }}>系统看板</h2>
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="文档总数"
              value={stats.documents}
              prefix={<FileTextOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="已索引文档"
              value={stats.completedDocs}
              prefix={<CheckCircleOutlined style={{ color: '#52c41a' }} />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="用户总数"
              value={stats.users}
              prefix={<UserOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="对话次数"
              value={stats.chats}
              prefix={<MessageOutlined />}
            />
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="测试大纲总数"
              value={stats.outlines}
              prefix={<BookOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="已生成用例"
              value={stats.completedOutlines}
              prefix={<CheckCircleOutlined style={{ color: '#52c41a' }} />}
            />
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} lg={12}>
          <Card title="最近上传的文档">
            <List
              dataSource={recentDocs}
              renderItem={(item) => (
                <List.Item>
                  <List.Item.Meta
                    title={item.original_name}
                    description={
                      <Space>
                        <Tag color={item.status === 'completed' ? 'success' : item.status === 'failed' ? 'error' : 'processing'}>
                          {item.status}
                        </Tag>
                        <span>{new Date(item.created_at).toLocaleString()}</span>
                      </Space>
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
