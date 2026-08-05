import { Typography } from 'antd';
import type { ReactNode } from 'react';
import './index.css';

const { Title, Text } = Typography;

interface PageHeaderProps {
  title: string;
  subtitle?: string;
  extra?: ReactNode;
}

export default function PageHeader({ title, subtitle, extra }: PageHeaderProps) {
  return (
    <div className="page-header">
      <div className="page-header-copy">
        <Title level={3} className="page-header-title">
          {title}
        </Title>
        {subtitle && (
          <Text type="secondary" className="page-header-subtitle">
            {subtitle}
          </Text>
        )}
      </div>
      {extra && <div className="page-header-actions">{extra}</div>}
    </div>
  );
}
