import { Table } from 'antd';
import type { TableProps } from 'antd';

interface DataTableProps<T extends object = Record<string, any>> extends TableProps<T> {
  loading?: boolean;
}

export default function DataTable<T extends object = Record<string, any>>({
  loading,
  pagination,
  scroll,
  ...props
}: DataTableProps<T>) {
  return (
    <Table<T>
      loading={loading}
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
