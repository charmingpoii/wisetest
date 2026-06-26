import { Card, Typography } from 'antd';
import { RiseOutlined, FallOutlined } from '@ant-design/icons';
import type { ReactNode } from 'react';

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
      bodyStyle={{ padding: 20 }}
      style={{
        borderRadius: 12,
        boxShadow: '0 1px 2px rgba(0, 0, 0, 0.04), 0 4px 12px rgba(0, 0, 0, 0.04)',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
        <div
          style={{
            width: 48,
            height: 48,
            borderRadius: 12,
            background: `${color}15`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color,
            fontSize: 24,
            flexShrink: 0,
          }}
        >
          {icon}
        </div>
        <div style={{ minWidth: 0 }}>
          <Text type="secondary" style={{ fontSize: 13 }}>
            {title}
          </Text>
          <div
            style={{
              fontSize: 28,
              fontWeight: 700,
              lineHeight: 1.2,
              color: '#1f2937',
              marginTop: 4,
            }}
          >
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
