import { useState, useEffect, useCallback } from 'react';
import {
  Table, Button, Upload, message, Tag, Space, Popconfirm, Progress,
  Input, Card, Tree, Modal, Form, TreeSelect,
} from 'antd';
import {
  UploadOutlined, DeleteOutlined, ReloadOutlined, SearchOutlined,
  FolderOutlined, PlusOutlined, EditOutlined, FolderOpenOutlined,
} from '@ant-design/icons';
import { useAuthStore } from '@/stores/authStore';
import {
  getDocuments, uploadDocument, deleteDocument, reindexDocument,
  updateDocumentCategory, getCategoryTree, createCategory, updateCategory, deleteCategory,
} from '@/api/document';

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
  const { hasPermission } = useAuthStore();

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const params: any = { keyword: keyword || undefined };
      if (selectedCategoryId !== null) {
        params.category_id = selectedCategoryId;
      }
      const res = await getDocuments(params);
      setData(res.items || []);
    } finally {
      setLoading(false);
    }
  }, [keyword, selectedCategoryId]);

  const fetchCategories = async () => {
    try {
      const res = await getCategoryTree();
      // 兼容直接返回数组或包装格式 { code, data }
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

  const handleUpload = async (file: File) => {
    // 与后端 MAX_UPLOAD_SIZE / nginx client_max_body_size 保持一致，超限直接拦截并给出明确提示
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
      message.success('重新索引已开始');
    } catch (e) {
      message.error('重新索引失败');
    }
  };

  const handleMoveDoc = async (values: any) => {
    if (!movingDocId) return;
    try {
      await updateDocumentCategory(movingDocId, values.category_id ?? null);
      message.success('移动成功');
      setMoveModalVisible(false);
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
      fetchCategories();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '操作失败');
    }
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
          <span>{n.name}</span>
          {hasPermission('document:update') && (
            <Space size={4} onClick={(e) => e.stopPropagation()}>
              <Button
                type="text"
                size="small"
                icon={<PlusOutlined />}
                title="添加子分类"
                onClick={() => {
                  setEditingCat(null);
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
                  catForm.setFieldsValue(n);
                  setCatModalVisible(true);
                }}
              />
              <Popconfirm title="确认删除?" onConfirm={() => handleDeleteCategory(n.id)}>
                <Button type="text" size="small" danger icon={<DeleteOutlined />} title="删除" />
              </Popconfirm>
            </Space>
          )}
        </div>
      ),
      key: String(n.id),
      icon: ({ selected }: any) => (selected ? <FolderOpenOutlined /> : <FolderOutlined />),
      children: n.children?.length ? buildTreeData(n.children) : undefined,
    }));
  };

  // 将分类树转换为 TreeSelect 可用格式，编辑时禁用当前节点及其子节点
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

  // 按名称过滤分类树，保留命中节点的父级路径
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
      render: (s: string) => {
        const colorMap: Record<string, string> = {
          pending: 'default',
          processing: 'processing',
          completed: 'success',
          failed: 'error',
        };
        const textMap: Record<string, string> = {
          pending: '待处理',
          processing: '处理中',
          completed: '已完成',
          failed: '失败',
        };
        return <Tag color={colorMap[s]}>{textMap[s] || s}</Tag>;
      },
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
      width: 260,
      render: (_: any, record: any) => (
        <Space>
          {hasPermission('document:update') && (
            <>
              <Button
                size="small"
                icon={<ReloadOutlined />}
                onClick={() => handleReindex(record.id)}
                disabled={record.status === 'processing'}
              >
                重新索引
              </Button>
              <Button
                size="small"
                onClick={() => {
                  setMovingDocId(record.id);
                  moveForm.setFieldsValue({ category_id: record.category_id });
                  setMoveModalVisible(true);
                }}
              >
                移动
              </Button>
            </>
          )}
          {hasPermission('document:delete') && (
            <Popconfirm
              title="确认删除?"
              onConfirm={() => handleDelete(record.id)}
            >
              <Button size="small" danger icon={<DeleteOutlined />}>
                删除
              </Button>
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ];

  return (
    <div style={{ display: 'flex', gap: 16 }}>
      {/* Left: Category Tree */}
      <Card
        style={{ width: 260, flexShrink: 0 }}
        title={
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span>文档分类</span>
            {hasPermission('document:create') && (
              <Button
                type="primary"
                size="small"
                icon={<PlusOutlined />}
                onClick={() => {
                  setEditingCat(null);
                  catForm.resetFields();
                  setCatModalVisible(true);
                }}
              >
                新建
              </Button>
            )}
          </div>
        }
      >
        <Input.Search
          placeholder="搜索分类"
          allowClear
          size="small"
          value={categorySearch}
          onChange={(e) => setCategorySearch(e.target.value)}
          style={{ marginBottom: 12 }}
        />
        <Tree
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
      </Card>

      {/* Right: Document Table */}
      <div style={{ flex: 1, minWidth: 0 }}>
        <h2 style={{ marginBottom: 16 }}>文档管理</h2>
        <Card style={{ marginBottom: 16 }}>
          <Space wrap>
            <Input.Search
              placeholder="搜索文件名"
              allowClear
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              onSearch={fetchData}
              style={{ width: 300 }}
              prefix={<SearchOutlined />}
            />
            {hasPermission('document:create') && (
              <Upload
                beforeUpload={handleUpload}
                showUploadList={false}
                accept=".pdf,.doc,.docx,.txt,.md,.markdown,.xlsx,.xls,.xmind"
              >
                <Button type="primary" icon={<UploadOutlined />} loading={uploading}>
                  {selectedCategoryId ? '上传到当前分类' : '上传文档'}
                </Button>
              </Upload>
            )}
          </Space>
          {uploading && uploadPercent > 0 && (
            <Progress percent={uploadPercent} style={{ marginTop: 12 }} />
          )}
        </Card>

        <Table
          rowKey="id"
          columns={columns}
          dataSource={data}
          loading={loading}
          pagination={{ pageSize: 10 }}
        />
      </div>

      {/* Category Modal */}
      <Modal
        title={editingCat ? '编辑分类' : '新建分类'}
        open={catModalVisible}
        onOk={handleSaveCategory}
        onCancel={() => setCatModalVisible(false)}
      >
        <Form form={catForm} layout="vertical">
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

      {/* Move Document Modal */}
      <Modal
        title="移动文档到分类"
        open={moveModalVisible}
        onOk={() => moveForm.submit()}
        onCancel={() => setMoveModalVisible(false)}
      >
        <Form form={moveForm} layout="vertical" onFinish={handleMoveDoc}>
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
