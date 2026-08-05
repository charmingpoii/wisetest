import { useState, useEffect, useCallback } from 'react';
import {
  Button, Upload, message, Tag, Progress,
  Input, Tree, Modal, Form, TreeSelect, Space,
} from 'antd';
import {
  UploadOutlined, DeleteOutlined, ReloadOutlined,
  FolderOutlined, PlusOutlined, EditOutlined, FolderOpenOutlined,
  ReadOutlined,
} from '@ant-design/icons';
import { useAuthStore } from '@/stores/authStore';
import {
  getDocuments, uploadDocument, deleteDocument, reindexDocument,
  updateDocumentCategory, getCategoryTree, createCategory, updateCategory, deleteCategory,
  convertDocumentWiki,
} from '@/api/document';
import PageHeader from '@/components/PageHeader';
import DataTable from '@/components/DataTable';
import ActionButtonGroup from '@/components/ActionButtonGroup';
import ContentPanel from '@/components/ContentPanel';
import PageToolbar from '@/components/PageToolbar';
import StatusTag from '@/components/StatusTag';
import { confirmDiscardChanges, useUnsavedChanges } from '@/components/Workspace/context';
import './index.css';

const docStatusMap: Record<string, { text: string; color: string }> = {
  pending: { text: '待处理', color: 'warning' },
  processing: { text: '处理中', color: 'processing' },
  completed: { text: '已完成', color: 'success' },
  failed: { text: '失败', color: 'error' },
};

export default function DocumentManage() {
  const [data, setData] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadPercent, setUploadPercent] = useState(0);
  const [keyword, setKeyword] = useState('');
  const [selectedCategoryId, setSelectedCategoryId] = useState<number | null>(null);
  const [categoryTree, setCategoryTree] = useState<any[]>([]);
  const [categorySearch, setCategorySearch] = useState('');
  const [catModalVisible, setCatModalVisible] = useState(false);
  const [editingCat, setEditingCat] = useState<any>(null);
  const [moveModalVisible, setMoveModalVisible] = useState(false);
  const [movingDocId, setMovingDocId] = useState<number | null>(null);
  const [catForm] = Form.useForm();
  const [moveForm] = Form.useForm();
  const [categoryFormDirty, setCategoryFormDirty] = useState(false);
  const [moveFormDirty, setMoveFormDirty] = useState(false);
  const { hasPermission } = useAuthStore();
  useUnsavedChanges((catModalVisible && categoryFormDirty) || (moveModalVisible && moveFormDirty));

  const fetchData = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const params: any = { keyword: keyword || undefined };
      if (selectedCategoryId !== null) {
        params.category_id = selectedCategoryId;
      }
      const res = await getDocuments(params);
      setData(res.items || []);
    } finally {
      if (!silent) setLoading(false);
    }
  }, [keyword, selectedCategoryId]);

  const fetchCategories = async () => {
    try {
      const res = await getCategoryTree();
      const tree = Array.isArray(res) ? res : res?.data || [];
      setCategoryTree(tree);
    } catch (e: any) {
      console.error('获取分类失败:', e?.message || e);
    }
  };

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  useEffect(() => {
    fetchCategories();
  }, []);

  const hasActiveDocumentJobs = data.some((document) =>
    ['pending', 'processing'].includes(document.status)
    || ['pending', 'processing'].includes(document.wiki_status)
  );

  useEffect(() => {
    if (!hasActiveDocumentJobs) return;
    const intervalId = window.setInterval(() => {
      void fetchData(true);
    }, 3000);
    return () => window.clearInterval(intervalId);
  }, [fetchData, hasActiveDocumentJobs]);

  const handleUpload = async (file: File) => {
    const MAX_UPLOAD_MB = 5;
    if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
      message.error(`文件大小超过 ${MAX_UPLOAD_MB}MB 限制，请压缩或拆分后再上传`);
      return false;
    }
    setUploading(true);
    setUploadPercent(0);
    try {
      await uploadDocument(file, selectedCategoryId || undefined, (p) => setUploadPercent(p));
      message.success('上传成功');
      fetchData();
    } catch (e) {
      message.error('上传失败');
    } finally {
      setUploading(false);
      setUploadPercent(0);
    }
    return false;
  };

  const handleDelete = async (id: number) => {
    try {
      await deleteDocument(id);
      message.success('删除成功');
      fetchData();
    } catch (e) {
      message.error('删除失败');
    }
  };

  const handleReindex = async (id: number) => {
    try {
      await reindexDocument(id);
      fetchData();
      message.success('重新索引已开始');
    } catch (e) {
      message.error('重新索引失败');
    }
  };

  const handleConvertWiki = async (id: number) => {
    try {
      await convertDocumentWiki(id);
      message.success('Wiki 转换已启动');
      fetchData();
    } catch (e) {
      message.error('Wiki 转换失败');
    }
  };

  const handleMoveDoc = async (values: any) => {
    if (!movingDocId) return;
    try {
      await updateDocumentCategory(movingDocId, values.category_id ?? null);
      message.success('移动成功');
      setMoveModalVisible(false);
      setMoveFormDirty(false);
      fetchData();
    } catch (e: any) {
      console.error('移动文档失败:', e);
      message.error(e?.response?.data?.detail || '移动失败');
    }
  };

  const handleSaveCategory = async () => {
    const values = await catForm.validateFields();
    try {
      if (editingCat) {
        await updateCategory(editingCat.id, values);
        message.success('更新成功');
      } else {
        await createCategory(values);
        message.success('创建成功');
      }
      setCatModalVisible(false);
      setCategoryFormDirty(false);
      fetchCategories();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '操作失败');
    }
  };

  const requestCloseCategoryModal = async () => {
    if (categoryFormDirty && !(await confirmDiscardChanges('当前分类信息将被清空。'))) return;
    setCatModalVisible(false);
    setCategoryFormDirty(false);
    catForm.resetFields();
  };

  const requestCloseMoveModal = async () => {
    if (moveFormDirty && !(await confirmDiscardChanges('当前文档移动设置将被清空。'))) return;
    setMoveModalVisible(false);
    setMoveFormDirty(false);
    moveForm.resetFields();
  };

  const handleDeleteCategory = async (id: number) => {
    try {
      await deleteCategory(id);
      message.success('删除成功');
      fetchCategories();
      if (selectedCategoryId === id) {
        setSelectedCategoryId(null);
      }
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '删除失败');
    }
  };

  const buildTreeData = (nodes: any[]): any[] => {
    if (!Array.isArray(nodes)) return [];
    return nodes.map((n) => ({
      title: (
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%' }}>
          <span className="document-category-name" title={n.name}>{n.name}</span>
          {hasPermission('document:update') && (
            <div className="document-category-actions" onClick={(e) => e.stopPropagation()}>
              <Button
                type="text"
                size="small"
                icon={<PlusOutlined />}
                title="添加子分类"
                onClick={() => {
                  setEditingCat(null);
                  setCategoryFormDirty(false);
                  catForm.resetFields();
                  catForm.setFieldsValue({ parent_id: n.id });
                  setCatModalVisible(true);
                }}
              />
              <Button
                type="text"
                size="small"
                icon={<EditOutlined />}
                title="编辑"
                onClick={() => {
                  setEditingCat(n);
                  setCategoryFormDirty(false);
                  catForm.setFieldsValue(n);
                  setCatModalVisible(true);
                }}
              />
              <Button
                type="text"
                size="small"
                danger
                icon={<DeleteOutlined />}
                title="删除"
                onClick={() => handleDeleteCategory(n.id)}
              />
            </div>
          )}
        </div>
      ),
      key: String(n.id),
      icon: ({ selected }: any) => (selected ? <FolderOpenOutlined /> : <FolderOutlined />),
      children: n.children?.length ? buildTreeData(n.children) : undefined,
    }));
  };

  const buildSelectTreeData = (nodes: any[], disabledIds?: Set<number>): any[] => {
    if (!Array.isArray(nodes)) return [];
    return nodes.map((n) => ({
      title: n.name,
      value: n.id,
      key: String(n.id),
      disabled: disabledIds ? disabledIds.has(n.id) : false,
      children: n.children?.length ? buildSelectTreeData(n.children, disabledIds) : undefined,
    }));
  };

  const getDisabledCategoryIds = (rootId: number | null): Set<number> => {
    if (!rootId) return new Set();
    const disabled = new Set<number>();
    const findNode = (nodes: any[], id: number): any | null => {
      for (const n of nodes) {
        if (n.id === id) return n;
        if (n.children) {
          const found = findNode(n.children, id);
          if (found) return found;
        }
      }
      return null;
    };
    const collect = (node: any) => {
      disabled.add(node.id);
      node.children?.forEach(collect);
    };
    const node = findNode(categoryTree, rootId);
    if (node) collect(node);
    return disabled;
  };

  const parentSelectTreeData = buildSelectTreeData(
    categoryTree,
    editingCat ? getDisabledCategoryIds(editingCat.id) : undefined
  );

  const moveSelectTreeData = buildSelectTreeData(categoryTree);

  const filterTreeNodes = (nodes: any[], search: string): any[] => {
    if (!search.trim()) return nodes;
    const lower = search.toLowerCase();
    return nodes
      .map((n) => {
        const filteredChildren = n.children ? filterTreeNodes(n.children, search) : [];
        const match = n.name.toLowerCase().includes(lower);
        if (match || filteredChildren.length > 0) {
          return { ...n, children: filteredChildren.length > 0 ? filteredChildren : n.children };
        }
        return null;
      })
      .filter(Boolean) as any[];
  };

  const filteredCategoryTree = categorySearch.trim()
    ? filterTreeNodes(categoryTree, categorySearch)
    : categoryTree;

  const filteredTreeData = [
    { title: '全部文档', key: 'all', icon: <FolderOutlined /> },
    ...(filteredCategoryTree.length > 0 ? buildTreeData(filteredCategoryTree) : []),
  ];

  const columns = [
    {
      title: '文件名',
      dataIndex: 'original_name',
      key: 'original_name',
      ellipsis: true,
    },
    {
      title: '分类',
      dataIndex: 'category_name',
      key: 'category_name',
      width: 120,
      render: (t: string) => <Tag>{t || '未分类'}</Tag>,
    },
    {
      title: '类型',
      dataIndex: 'file_type',
      key: 'file_type',
      width: 80,
      render: (t: string) => <Tag>{t}</Tag>,
    },
    {
      title: '大小',
      key: 'file_size',
      width: 100,
      render: (_: any, record: any) => `${(record.file_size / 1024).toFixed(1)} KB`,
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: string) => <StatusTag status={s} mapping={docStatusMap} />,
    },
    {
      title: '分块数',
      dataIndex: 'chunk_count',
      key: 'chunk_count',
      width: 80,
    },
    {
      title: '操作',
      key: 'action',
      width: 180,
      render: (_: any, record: any) => (
        <ActionButtonGroup
          actions={[
            hasPermission('document:update') && {
              key: 'reindex',
              icon: <ReloadOutlined />,
              label: '重新索引',
              onClick: () => handleReindex(record.id),
              disabled: record.status === 'processing',
            },
          ].filter(Boolean) as any}
          moreActions={[
            hasPermission('document:update') && {
              key: 'wiki',
              icon: <ReadOutlined />,
              label: '转 Wiki',
              onClick: () => handleConvertWiki(record.id),
              disabled: record.wiki_status === 'processing',
            },
            hasPermission('document:update') && {
              key: 'move',
              label: '移动',
              onClick: () => {
                setMovingDocId(record.id);
                setMoveFormDirty(false);
                moveForm.setFieldsValue({ category_id: record.category_id });
                setMoveModalVisible(true);
              },
            },
            hasPermission('document:delete') && {
              key: 'delete',
              icon: <DeleteOutlined />,
              label: '删除',
              danger: true,
              confirmTitle: '确认删除?',
              onClick: () => handleDelete(record.id),
            },
          ].filter(Boolean) as any}
        />
      ),
    },
  ];

  const uploadButton = hasPermission('document:create') ? (
    <Upload
      beforeUpload={handleUpload}
      showUploadList={false}
      accept=".pdf,.doc,.docx,.txt,.md,.markdown,.xlsx,.xls,.xmind,.png,.jpg,.jpeg,.gif,.webp,.mp3,.wav,.m4a,.mp4,.webm,.mov"
    >
      <Button type="primary" icon={<UploadOutlined />} loading={uploading}>
        {selectedCategoryId ? '上传到当前分类' : '上传文档'}
      </Button>
    </Upload>
  ) : null;

  return (
    <div className="document-page">
      <PageHeader title="文档管理" subtitle="分类维护、索引状态与知识库文档处理" />

      <div className="document-layout">
        <ContentPanel
          className="document-category-panel"
          title="文档分类"
          extra={hasPermission('document:create') ? (
            <Button
              type="text"
              size="small"
              icon={<PlusOutlined />}
              aria-label="新建分类"
              title="新建分类"
              onClick={() => {
                setEditingCat(null);
                setCategoryFormDirty(false);
                catForm.resetFields();
                setCatModalVisible(true);
              }}
            />
          ) : undefined}
        >
          <Input.Search
            className="document-category-search"
            placeholder="搜索分类"
            allowClear
            size="small"
            value={categorySearch}
            onChange={(e) => setCategorySearch(e.target.value)}
          />
          <Tree
            className="document-category-tree"
            treeData={filteredTreeData}
            selectedKeys={[selectedCategoryId === null ? 'all' : String(selectedCategoryId)]}
            onSelect={(keys) => {
              const key = keys[0];
              if (!key || key === 'all') {
                setSelectedCategoryId(null);
              } else {
                setSelectedCategoryId(Number(key));
              }
            }}
            defaultExpandAll
          />
        </ContentPanel>

        <div className="document-main">
          <PageToolbar
            filters={
              <Input.Search
                className="document-file-search"
                placeholder="搜索文件名"
                allowClear
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                onSearch={() => fetchData()}
              />
            }
            meta={`共 ${data.length} 个文档`}
            actions={
              <Space size={8}>
                <Button icon={<ReloadOutlined />} loading={loading} onClick={() => fetchData()}>
                  刷新
                </Button>
                {uploadButton}
              </Space>
            }
          />
          {uploading && uploadPercent > 0 && (
            <div className="document-upload-progress">
              <Progress percent={uploadPercent} size="small" />
            </div>
          )}
          <ContentPanel className="document-table-panel" flush>
            <DataTable
              rowKey="id"
              columns={columns}
              dataSource={data}
              loading={loading}
              pagination={{ pageSize: 10 }}
              emptyTitle="暂无文档"
              emptyDescription="上传文档后，可在这里查看解析与索引状态。"
              emptyAction={uploadButton}
            />
          </ContentPanel>
        </div>
      </div>

      <Modal
        title={editingCat ? '编辑分类' : '新建分类'}
        open={catModalVisible}
        onOk={handleSaveCategory}
        onCancel={requestCloseCategoryModal}
      >
        <Form form={catForm} layout="vertical" onValuesChange={() => setCategoryFormDirty(true)}>
          <Form.Item name="name" label="分类名称" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="parent_id" label="上级分类">
            <TreeSelect
              allowClear
              placeholder="不选则为顶级分类"
              treeData={parentSelectTreeData}
            />
          </Form.Item>
          <Form.Item name="sort_order" label="排序" initialValue={0}>
            <Input type="number" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="移动文档到分类"
        open={moveModalVisible}
        onOk={() => moveForm.submit()}
        onCancel={requestCloseMoveModal}
      >
        <Form form={moveForm} layout="vertical" onFinish={handleMoveDoc} onValuesChange={() => setMoveFormDirty(true)}>
          <Form.Item name="category_id" label="目标分类">
            <TreeSelect
              placeholder="选择分类，清空表示未分类"
              treeData={moveSelectTreeData}
              allowClear
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
