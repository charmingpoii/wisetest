import { render, screen } from '@testing-library/react';
import { Button } from 'antd';
import { describe, expect, it } from 'vitest';
import ContentPanel from '@/components/ContentPanel';
import DataTable from '@/components/DataTable';
import PageToolbar from './index';

describe('page presentation primitives', () => {
  it('keeps filters, metadata and actions in named toolbar regions', () => {
    const { container } = render(
      <PageToolbar
        filters={<label>搜索<input aria-label="搜索" /></label>}
        meta="共 3 条"
        actions={<Button>新建</Button>}
      />,
    );

    expect(screen.getByLabelText('搜索')).toBeInTheDocument();
    expect(screen.getByText('共 3 条')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /新\s*建/ })).toBeInTheDocument();
    expect(container.querySelector('.page-toolbar-filters')).toBeInTheDocument();
    expect(container.querySelector('.page-toolbar-actions')).toBeInTheDocument();
  });

  it('supports framed content with a flush body', () => {
    const { container } = render(
      <ContentPanel title="文档列表" extra={<Button>刷新</Button>} flush>
        <div>内容</div>
      </ContentPanel>,
    );

    expect(screen.getByRole('heading', { name: '文档列表' })).toBeInTheDocument();
    expect(container.querySelector('.content-panel-flush')).toBeInTheDocument();
  });

  it('renders an actionable table empty state', () => {
    render(
      <DataTable
        rowKey="id"
        columns={[{ title: '名称', dataIndex: 'name' }]}
        dataSource={[]}
        pagination={false}
        emptyTitle="暂无文档"
        emptyDescription="上传后会显示在这里。"
        emptyAction={<Button>上传文档</Button>}
      />,
    );

    expect(screen.getByText('暂无文档')).toBeInTheDocument();
    expect(screen.getByText('上传后会显示在这里。')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '上传文档' })).toBeInTheDocument();
  });
});
