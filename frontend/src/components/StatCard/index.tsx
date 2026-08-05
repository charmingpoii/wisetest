import { Card, Typography } from 'antd';
import { RiseOutlined, FallOutlined } from '@ant-design/icons';
import type { ReactNode } from 'react';
import './index.css';

const { Text } = Typography;

interface StatCardProps {
  title: string;
  value: string | number;
  icon: ReactNode;
  color?: string;
  trend?: number;
}

export default function StatCard({
  title,
  value,
  icon,
  color = '#2563eb',
  trend,
}: StatCardProps) {
  return (
    <Card
      className="stat-card"
      bodyStyle={{ padding: 18 }}
    >
      <div className="stat-card-layout">
        <div
          className="stat-card-icon"
          style={{
            background: `${color}15`,
            color,
          }}
        >
          {icon}
        </div>
        <div className="stat-card-copy">
          <Text type="secondary" className="stat-card-label">
            {title}
          </Text>
          <div className="stat-card-value">
            {value}
          </div>
          {trend !== undefined && (
            <div style={{ marginTop: 4, display: 'flex', alignItems: 'center', gap: 4 }}>
              {trend >= 0 ? (
                <RiseOutlined style={{ color: '#22c55e', fontSize: 12 }} />
              ) : (
                <FallOutlined style={{ color: '#ef4444', fontSize: 12 }} />
              )}
              <Text type={trend >= 0 ? 'success' : 'danger'} style={{ fontSize: 12 }}>
                {Math.abs(trend)}%
              </Text>
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}
