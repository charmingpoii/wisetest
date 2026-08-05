import { Empty, Table } from 'antd';
import type { ReactNode } from 'react';
import type { TableProps } from 'antd';
import './index.css';

interface DataTableProps<T extends object = Record<string, any>> extends TableProps<T> {
  loading?: boolean;
  emptyTitle?: string;
  emptyDescription?: ReactNode;
  emptyAction?: ReactNode;
}

export default function DataTable<T extends object = Record<string, any>>({
  loading,
  pagination,
  scroll,
  locale,
  emptyTitle = '暂无数据',
  emptyDescription,
  emptyAction,
  ...props
}: DataTableProps<T>) {
  const emptyText = locale?.emptyText || (
    <Empty
      image={Empty.PRESENTED_IMAGE_SIMPLE}
      description={
        <div className="data-table-empty-copy">
          <strong>{emptyTitle}</strong>
          {emptyDescription && <span>{emptyDescription}</span>}
        </div>
      }
    >
      {emptyAction}
    </Empty>
  );

  return (
    <Table<T>
      loading={loading}
      locale={{ ...locale, emptyText }}
      pagination={
        pagination === false
          ? false
          : {
              showSizeChanger: true,
              defaultPageSize: 20,
              showTotal: (total) => `共 ${total} 条`,
              ...pagination,
            }
      }
      scroll={{ x: 'max-content', ...scroll }}
      {...props}
    />
  );
}
