import { useState, useEffect, useCallback } from 'react';
import {
  Table, Button, Upload, message, Tag, Space, Modal, Spin, Dropdown,
  Input, Radio, Form, TreeSelect, Select,
} from 'antd';
import {
  UploadOutlined, DeleteOutlined, ReloadOutlined, DownloadOutlined,
  EyeOutlined, MoreOutlined, PlusOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { useAuthStore } from '@/stores/authStore';
import {
  createOutline, getOutlines, deleteOutline, regenerateOutline,
  previewOutline, downloadOutline,
} from '@/api/testcase';
import { getCategoryTree } from '@/api/document';
import { getRuleTemplates, getMyDefaultTemplate } from '@/api/ruleTemplate';

const outlineStatusMap: Record<string, { text: string; color: string }> = {
  pending: { text: '等待中', color: 'default' },
  generating: { text: '生成中', color: 'processing' },
  completed: { text: '已完成', color: 'success' },
  failed: { text: '失败', color: 'error' },
};

type InputMode = 'file_only' | 'text_only' | 'mixed';

export default function TestCaseManage() {
  const [outlines, setOutlines] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);

  const [previewVisible, setPreviewVisible] = useState(false);
  const [previewData, setPreviewData] = useState<any[]>([]);
  const [previewColumns, setPreviewColumns] = useState<any[]>([]);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewTitle, setPreviewTitle] = useState('预览');
  const [previewTotal, setPreviewTotal] = useState(0);
  const [previewPagination, setPreviewPagination] = useState({ current: 1, pageSize: 10 });
  const [previewOutlineId, setPreviewOutlineId] = useState<number | null>(null);

  // 新建大纲 Modal 状态
  const [createModalVisible, setCreateModalVisible] = useState(false);
  const [inputMode, setInputMode] = useState<InputMode>('mixed');
  const [title, setTitle] = useState('');
  const [supplement, setSupplement] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [selectedCategoryIds, setSelectedCategoryIds] = useState<number[]>([]);
  const [categoryTreeData, setCategoryTreeData] = useState<any[]>([]);
  const [ruleTemplates, setRuleTemplates] = useState<any[]>([]);
  const [selectedRuleTemplateId, setSelectedRuleTemplateId] = useState<number | null>(null);
  const [defaultTemplateId, setDefaultTemplateId] = useState<number | null>(null);
  const [form] = Form.useForm();

  // 重新生成 Modal 状态
  const [regenerateModalVisible, setRegenerateModalVisible] = useState(false);
  const [regeneratingId, setRegeneratingId] = useState<number | null>(null);
  const [regenerateTemplateId, setRegenerateTemplateId] = useState<number | null>(null);
  const [regenerating, setRegenerating] = useState(false);

  const { hasPermission } = useAuthStore();

  const fetchOutlines = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getOutlines();
      setOutlines(res.items || []);
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '获取列表失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchOutlines();
  }, [fetchOutlines]);

  // 加载知识库分类树
  const loadCategoryTree = useCallback(async () => {
    try {
      const res = await getCategoryTree();
      const tree = (res.data || res || []).map((cat: any) => convertCategoryToTreeNode(cat));
      setCategoryTreeData(tree);
    } catch (e) {
      console.error('加载分类树失败', e);
    }
  }, []);

  useEffect(() => {
    loadCategoryTree();
  }, [loadCategoryTree]);

  // 加载规则模板列表
  const loadRuleTemplates = useCallback(async () => {
    try {
      const [listRes, defaultRes] = await Promise.all([
        getRuleTemplates({ scope: 'all', limit: 100 }),
        getMyDefaultTemplate(),
      ]);
      const list = listRes.items || [];
      setRuleTemplates(list);
      const def = defaultRes;
      const defId = def?.id || null;
      setDefaultTemplateId(defId);
      setSelectedRuleTemplateId(defId);
    } catch (e) {
      console.error('加载规则模板失败', e);
    }
  }, []);

  useEffect(() => {
    if (createModalVisible) {
      loadRuleTemplates();
    }
  }, [createModalVisible, loadRuleTemplates]);

  useEffect(() => {
    if (regenerateModalVisible) {
      loadRuleTemplates();
    }
  }, [regenerateModalVisible, loadRuleTemplates]);

  const convertCategoryToTreeNode = (cat: any): any => ({
    title: cat.name,
    value: cat.id,
    key: String(cat.id),
    children: (cat.children || []).map((child: any) => convertCategoryToTreeNode(child)),
  });

  const resetCreateForm = () => {
    setTitle('');
    setSupplement('');
    setFile(null);
    setInputMode('mixed');
    setSelectedCategoryIds([]);
    setSelectedRuleTemplateId(defaultTemplateId);
    form.resetFields();
  };

  const handleCreate = async () => {
    // 根据模式校验
    if (!title.trim()) {
      message.warning('请输入标题');
      return;
    }
    if (inputMode === 'file_only' && !file) {
      message.warning('请上传文件');
      return;
    }
    if (inputMode === 'text_only' && !supplement.trim()) {
      message.warning('请输入补充文字');
      return;
    }
    if (inputMode === 'mixed' && !file) {
      message.warning('请上传文件');
      return;
    }
    if (inputMode === 'mixed' && !supplement.trim()) {
      message.warning('请输入补充文字');
      return;
    }

    setCreating(true);
    try {
      await createOutline({
        title: title.trim(),
        file: inputMode === 'text_only' ? null : file,
        supplement: inputMode === 'file_only' ? undefined : supplement.trim(),
        categoryIds: selectedCategoryIds.length > 0 ? selectedCategoryIds : undefined,
        ruleTemplateId: selectedRuleTemplateId,
      });
      message.success('创建成功，正在生成测试用例');
      setCreateModalVisible(false);
      resetCreateForm();
      fetchOutlines();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '创建失败');
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await deleteOutline(id);
      message.success('删除成功');
      fetchOutlines();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '删除失败');
    }
  };

  const handleRegenerate = (record: any) => {
    setRegeneratingId(record.id);
    setRegenerateTemplateId(record.rule_template_id || defaultTemplateId);
    setRegenerateModalVisible(true);
  };

  const handleRegenerateConfirm = async () => {
    if (!regeneratingId) return;
    setRegenerating(true);
    try {
      await regenerateOutline(regeneratingId, regenerateTemplateId);
      message.success('正在重新生成');
      setRegenerateModalVisible(false);
      setRegeneratingId(null);
      fetchOutlines();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '重新生成失败');
    } finally {
      setRegenerating(false);
    }
  };

  const handleDownload = async (record: any) => {
    try {
      const blob = await downloadOutline(record.id);
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `${record.title}_测试用例.xlsx`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '下载失败');
    }
  };

  const fetchPreviewPage = async (id: number, page: number, pageSize: number) => {
    setPreviewLoading(true);
    try {
      const offset = (page - 1) * pageSize;
      const data = await previewOutline(id, pageSize, offset);
      const rows = data?.rows || [];
      const total = data?.total || 0;
      if (page === 1 && rows.length > 0) {
        const cols = Object.keys(rows[0]).map((key) => ({
          title: key,
          dataIndex: key,
          key,
          ellipsis: true,
        }));
        setPreviewColumns(cols);
      }
      setPreviewData(rows);
      setPreviewTotal(total);
      setPreviewPagination({ current: page, pageSize });
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '预览失败');
      setPreviewData([]);
    } finally {
      setPreviewLoading(false);
    }
  };

  const handlePreview = async (record: any) => {
    if (record.status !== 'completed') {
      message.warning('生成尚未完成，请稍后再试');
      return;
    }
    setPreviewTitle(`${record.title} - 预览`);
    setPreviewVisible(true);
    setPreviewOutlineId(record.id);
    setPreviewColumns([]);
    await fetchPreviewPage(record.id, 1, 10);
  };

  const columns = [
    { title: '标题', dataIndex: 'title', key: 'title', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (t: string) => {
        const s = outlineStatusMap[t] || { text: t, color: 'default' };
        return <Tag color={s.color}>{s.text}</Tag>;
      },
    },
    {
      title: '进度',
      key: 'progress',
      width: 120,
      render: (_: any, record: any) => (
        <span>
          {record.generated_count}/{record.total_scenes}
          {record.status === 'generating' && <Spin size="small" style={{ marginLeft: 8 }} />}
        </span>
      ),
    },
    {
      title: '生成结果',
      key: 'result',
      width: 120,
      render: (_: any, record: any) =>
        record.result_file_path ? (
          <Tag color="blue">Excel 已生成</Tag>
        ) : (
          <Tag>未生成</Tag>
        ),
    },
    {
      title: 'RAG',
      key: 'rag',
      width: 100,
      render: (_: any, record: any) =>
        record.use_rag ? (
          <Tag color="purple">知识增强</Tag>
        ) : (
          <span style={{ color: '#ccc' }}>-</span>
        ),
    },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      key: 'created_at',
      width: 170,
      render: (v: string) => (v ? dayjs(v).format('YYYY-MM-DD HH:mm:ss') : '-'),
    },
    {
      title: '操作',
      key: 'action',
      width: 280,
      render: (_: any, record: any) => (
        <Space>
          <Button
            type="text"
            size="small"
            icon={<EyeOutlined />}
            onClick={() => handlePreview(record)}
            disabled={record.status !== 'completed'}
          >
            预览
          </Button>
          <Button
            type="text"
            size="small"
            icon={<DownloadOutlined />}
            onClick={() => handleDownload(record)}
            disabled={record.status !== 'completed'}
          >
            下载
          </Button>
          <Dropdown
            menu={{
              items: [
                hasPermission('testcase:create') && {
                  key: 'regenerate',
                  label: '重新生成',
                  icon: <ReloadOutlined />,
                  onClick: () => handleRegenerate(record),
                },
                hasPermission('testcase:delete') && {
                  key: 'delete',
                  label: '删除',
                  icon: <DeleteOutlined />,
                  danger: true,
                  onClick: () => {
                    Modal.confirm({
                      title: '确认删除?',
                      content: `确定删除大纲 "${record.title}" 吗？`,
                      okText: '确认',
                      okType: 'danger',
                      cancelText: '取消',
                      onOk: () => handleDelete(record.id),
                    });
                  },
                },
              ].filter(Boolean) as any,
            }}
          >
            <Button type="text" size="small" icon={<MoreOutlined />}>
              更多
            </Button>
          </Dropdown>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <h2>测试用例生成</h2>
        {hasPermission('testcase:create') && (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateModalVisible(true)}>
            生成测试用例
          </Button>
        )}
      </div>

      <Table
        rowKey="id"
        columns={columns}
        dataSource={outlines}
        loading={loading}
        pagination={{ pageSize: 10 }}
      />

      {/* 新建大纲 Modal */}
      <Modal
        title="生成测试用例"
        open={createModalVisible}
        onCancel={() => {
          setCreateModalVisible(false);
          resetCreateForm();
        }}
        onOk={handleCreate}
        confirmLoading={creating}
        okText="创建并生成"
        cancelText="取消"
        width={560}
      >
        <Form layout="vertical" form={form}>
          <Form.Item label="标题 / 名称" required>
            <Input
              placeholder="请输入本次生成任务的名称，如：登录模块测试用例"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={100}
              showCount
            />
          </Form.Item>

          <Form.Item label="输入模式" required>
            <Radio.Group
              value={inputMode}
              onChange={(e) => setInputMode(e.target.value)}
              optionType="button"
              buttonStyle="solid"
            >
              <Radio.Button value="file_only">仅文件</Radio.Button>
              <Radio.Button value="text_only">仅文字</Radio.Button>
              <Radio.Button value="mixed">文件 + 补充</Radio.Button>
            </Radio.Group>
          </Form.Item>

          <Form.Item label="关联知识库分类">
            <TreeSelect
              treeData={categoryTreeData}
              value={selectedCategoryIds}
              onChange={(value) => setSelectedCategoryIds(value as number[])}
              treeCheckable
              showCheckedStrategy={TreeSelect.SHOW_PARENT}
              placeholder="请选择关联的业务模块分类（可多选）"
              style={{ width: '100%' }}
              allowClear
              maxTagCount={3}
            />
            <div style={{ marginTop: 4, color: '#888', fontSize: 12 }}>
              💡 选择关联分类后，系统会自动从知识库检索相关业务文档作为生成参考
            </div>
          </Form.Item>

          <Form.Item label="规则模板">
            <Select
              placeholder="选择规则模板（可选）"
              value={selectedRuleTemplateId}
              onChange={(val) => setSelectedRuleTemplateId(val)}
              allowClear
              loading={ruleTemplates.length === 0}
              options={ruleTemplates.map((t) => ({
                label: `${t.name} ${t.visibility === 'system' ? '[系统]' : t.visibility === 'public' ? '[公开]' : '[私有]'}`,
                value: t.id,
              }))}
            />
            <div style={{ marginTop: 4, color: '#888', fontSize: 12 }}>
              默认使用个人默认模板；未设置则使用系统默认规则
            </div>
          </Form.Item>

          {(inputMode === 'file_only' || inputMode === 'mixed') && (
            <Form.Item label="上传大纲文件" required>
              <Upload
                beforeUpload={() => false}
                onChange={(info: any) => {
                  const f = info.file?.originFileObj || info.file;
                  if (f && f instanceof File) {
                    setFile(f);
                  }
                }}
                onRemove={() => setFile(null)}
                maxCount={1}
                accept=".xmind,.md,.xlsx,.xls"
              >
                <Button icon={<UploadOutlined />}>{file ? file.name : '选择文件'}</Button>
              </Upload>
            </Form.Item>
          )}

          {(inputMode === 'text_only' || inputMode === 'mixed') && (
            <Form.Item
              label={inputMode === 'text_only' ? '测试大纲文字' : '补充文字'}
              required
            >
              <Input.TextArea
                placeholder={
                  inputMode === 'text_only'
                    ? '请直接输入测试大纲内容，系统将自动提取场景并生成用例...'
                    : '请补充额外的测试要求、关注重点或特殊场景说明...'
                }
                value={supplement}
                onChange={(e) => setSupplement(e.target.value)}
                rows={6}
                maxLength={5000}
                showCount
              />
              <div style={{ marginTop: 4, color: '#888', fontSize: 12 }}>
                💡 提示：可在补充文字中指定用例总数，例如“本次共生成 20 条用例”。系统会按场景数均分并约束生成数量。
              </div>
            </Form.Item>
          )}
        </Form>
      </Modal>

      {/* 重新生成 Modal */}
      <Modal
        title="重新生成测试用例"
        open={regenerateModalVisible}
        onCancel={() => {
          setRegenerateModalVisible(false);
          setRegeneratingId(null);
        }}
        onOk={handleRegenerateConfirm}
        confirmLoading={regenerating}
        okText="重新生成"
        cancelText="取消"
        width={480}
      >
        <Form layout="vertical">
          <Form.Item label="规则模板（可选）">
            <Select
              placeholder="选择规则模板，留空则沿用原模板"
              value={regenerateTemplateId}
              onChange={(val) => setRegenerateTemplateId(val)}
              allowClear
              options={ruleTemplates.map((t) => ({
                label: `${t.name} ${t.visibility === 'system' ? '[系统]' : t.visibility === 'public' ? '[公开]' : '[私有]'}`,
                value: t.id,
              }))}
            />
          </Form.Item>
        </Form>
      </Modal>

      {/* 预览 Modal */}
      <Modal
        title={previewTitle}
        open={previewVisible}
        onCancel={() => setPreviewVisible(false)}
        footer={null}
        width={960}
      >
        {previewLoading ? (
          <div style={{ textAlign: 'center', padding: 40 }}>
            <Spin size="large" />
            <p style={{ marginTop: 16 }}>正在加载预览...</p>
          </div>
        ) : (
          <Table
            rowKey={(_, index) => `row-${index}`}
            columns={previewColumns}
            dataSource={previewData}
            loading={previewLoading}
            pagination={{
              current: previewPagination.current,
              pageSize: previewPagination.pageSize,
              total: previewTotal,
              showSizeChanger: true,
              pageSizeOptions: ['10', '20', '50', '100'],
              onChange: (page, pageSize) => {
                if (previewOutlineId !== null) {
                  fetchPreviewPage(previewOutlineId, page, pageSize);
                }
              },
            }}
            scroll={{ x: 'max-content' }}
          />
        )}
      </Modal>
    </div>
  );
}
