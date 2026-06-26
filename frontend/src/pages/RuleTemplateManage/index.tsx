import { useState, useEffect, useCallback, useRef } from 'react';
import {
  Button, Upload, Modal, Form, Input, Radio, Tag, Space, message, Tooltip, Drawer,
} from 'antd';
import {
  UploadOutlined, DeleteOutlined, EditOutlined, EyeOutlined, StarOutlined,
  StarFilled, PlusOutlined, DownloadOutlined,
} from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import dayjs from 'dayjs';
import { useAuthStore } from '@/stores/authStore';
import {
  getRuleTemplates, createRuleTemplate, updateRuleTemplate, deleteRuleTemplate,
  setDefaultTemplate, getMyDefaultTemplate,
} from '@/api/ruleTemplate';
import PageHeader from '@/components/PageHeader';
import DataTable from '@/components/DataTable';
import ActionButtonGroup from '@/components/ActionButtonGroup';
import StatusTag from '@/components/StatusTag';

const visibilityMap: Record<string, { text: string; color: string; desc: string }> = {
  system: { text: '系统', color: 'processing', desc: '系统内置，所有用户可用，仅管理员可管理' },
  public: { text: '公开', color: 'success', desc: '所有用户可见可用，上传者和管理员可管理' },
  private: { text: '私有', color: 'default', desc: '仅上传者自己可见可用' },
};

const visibilityMapping: Record<string, { text: string; color: string }> = {
  system: { text: '系统', color: 'processing' },
  public: { text: '公开', color: 'success' },
  private: { text: '私有', color: 'default' },
};

const SAMPLE_DOWNLOAD_URL = '/api/rule-templates/sample';
const DRAWER_MIN_WIDTH = 400;
const DRAWER_MAX_WIDTH = 1200;
const DRAWER_DEFAULT_WIDTH = 600;

export default function RuleTemplateManage() {
  const [templates, setTemplates] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [defaultTemplateId, setDefaultTemplateId] = useState<number | null>(null);

  const [modalVisible, setModalVisible] = useState(false);
  const [modalTitle, setModalTitle] = useState('上传规则模板');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form] = Form.useForm();
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [previewVisible, setPreviewVisible] = useState(false);
  const [previewContent, setPreviewContent] = useState('');
  const [previewName, setPreviewName] = useState('');
  const [drawerWidth, setDrawerWidth] = useState(DRAWER_DEFAULT_WIDTH);
  const drawerResizeRef = useRef<{ startX: number; startWidth: number; isResizing: boolean }>({
    startX: 0,
    startWidth: DRAWER_DEFAULT_WIDTH,
    isResizing: false,
  });

  const { hasPermission } = useAuthStore();
  const canManageSystem = hasPermission('rule_template:manage_system');

  const fetchTemplates = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getRuleTemplates({ scope: 'all', limit: 100 });
      const items = res.items || [];
      setTemplates(canManageSystem ? items : items.filter((t: any) => t.visibility !== 'system'));
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '获取模板列表失败');
    } finally {
      setLoading(false);
    }
  }, [canManageSystem]);

  const fetchDefaultTemplate = useCallback(async () => {
    try {
      const res = await getMyDefaultTemplate();
      setDefaultTemplateId(res?.id || null);
    } catch (e) {
      console.error('获取默认模板失败', e);
    }
  }, []);

  useEffect(() => {
    fetchTemplates();
    fetchDefaultTemplate();
  }, [fetchTemplates, fetchDefaultTemplate]);

  const resetModal = () => {
    form.resetFields();
    setFile(null);
    setEditingId(null);
    setModalTitle('上传规则模板');
  };

  const handleOpenCreate = () => {
    resetModal();
    setModalVisible(true);
  };

  const handleOpenEdit = (record: any) => {
    setEditingId(record.id);
    setModalTitle('编辑规则模板');
    form.setFieldsValue({
      name: record.name,
      description: record.description,
      visibility: record.visibility,
    });
    setFile(null);
    setModalVisible(true);
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    if (!editingId && !file) {
      message.warning('请上传模板文件');
      return;
    }
    if (values.visibility === 'system' && !canManageSystem) {
      message.warning('无权创建/修改系统级模板');
      return;
    }

    setSubmitting(true);
    try {
      if (editingId) {
        await updateRuleTemplate(editingId, {
          name: values.name,
          description: values.description,
          visibility: values.visibility,
          file: file || undefined,
        });
        message.success('更新成功');
      } else {
        await createRuleTemplate({
          name: values.name,
          description: values.description,
          visibility: values.visibility,
          file: file!,
        });
        message.success('上传成功');
      }
      setModalVisible(false);
      resetModal();
      fetchTemplates();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '操作失败');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (record: any) => {
    if (record.visibility === 'system' && !canManageSystem) {
      message.warning('无权删除系统模板');
      return;
    }
    Modal.confirm({
      title: '确认删除',
      content: '删除后该模板将不再可用，已生成的记录不受影响。确定删除吗？',
      okText: '删除',
      okType: 'danger',
      cancelText: '取消',
      onOk: async () => {
        try {
          await deleteRuleTemplate(record.id);
          message.success('删除成功');
          if (defaultTemplateId === record.id) {
            setDefaultTemplateId(null);
          }
          fetchTemplates();
        } catch (e: any) {
          message.error(e?.response?.data?.detail || '删除失败');
        }
      },
    });
  };

  const handleSetDefault = async (id: number | null) => {
    try {
      await setDefaultTemplate(id);
      setDefaultTemplateId(id);
      message.success(id ? '已设为默认模板' : '已取消默认模板');
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '设置失败');
    }
  };

  const handleDownloadSample = () => {
    const link = document.createElement('a');
    link.href = SAMPLE_DOWNLOAD_URL;
    link.download = 'ai_test_case_rules_sample.md';
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const handlePreview = (record: any) => {
    setPreviewName(record.name);
    setPreviewContent(record.content || '无内容');
    setPreviewVisible(true);
  };

  const startResize = (e: React.MouseEvent) => {
    drawerResizeRef.current = {
      startX: e.clientX,
      startWidth: drawerWidth,
      isResizing: true,
    };
    document.addEventListener('mousemove', handleResize);
    document.addEventListener('mouseup', stopResize);
  };

  const handleResize = (e: MouseEvent) => {
    const { startX, startWidth, isResizing } = drawerResizeRef.current;
    if (!isResizing) return;
    const delta = startX - e.clientX;
    const newWidth = Math.min(
      Math.max(startWidth + delta, DRAWER_MIN_WIDTH),
      DRAWER_MAX_WIDTH
    );
    setDrawerWidth(newWidth);
  };

  const stopResize = () => {
    drawerResizeRef.current.isResizing = false;
    document.removeEventListener('mousemove', handleResize);
    document.removeEventListener('mouseup', stopResize);
  };

  const canEditRecord = (record: any) => {
    if (hasPermission('testcase:update')) {
      if (record.visibility === 'system') {
        return canManageSystem;
      }
      return true;
    }
    return false;
  };

  const canDeleteRecord = (record: any) => {
    if (hasPermission('testcase:delete')) {
      if (record.visibility === 'system') {
        return canManageSystem;
      }
      return true;
    }
    return false;
  };

  const columns = [
    {
      title: '名称',
      dataIndex: 'name',
      key: 'name',
      render: (text: string, record: any) => (
        <Space>
          {text}
          {record.id === defaultTemplateId && <Tag color="warning">默认</Tag>}
        </Space>
      ),
    },
    {
      title: (
        <Tooltip title="系统：所有用户可用，仅管理员管理；公开：所有用户可用；私有：仅自己可用">
          <span>可见性 ℹ️</span>
        </Tooltip>
      ),
      dataIndex: 'visibility',
      key: 'visibility',
      width: 110,
      render: (v: string) => (
        <Tooltip title={visibilityMap[v]?.desc}>
          <StatusTag status={v} mapping={visibilityMapping} />
        </Tooltip>
      ),
    },
    {
      title: '描述',
      dataIndex: 'description',
      key: 'description',
      ellipsis: true,
    },
    {
      title: '文件大小',
      dataIndex: 'file_size',
      key: 'file_size',
      width: 100,
      render: (v: number) => `${(v / 1024).toFixed(1)} KB`,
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
      width: 160,
      render: (_: any, record: any) => {
        const isDefault = record.id === defaultTemplateId;
        return (
          <ActionButtonGroup
            actions={[
              {
                key: 'preview',
                icon: <EyeOutlined />,
                label: '在线预览',
                onClick: () => handlePreview(record),
              },
            ]}
            moreActions={[
              {
                key: 'default',
                icon: isDefault ? <StarFilled /> : <StarOutlined />,
                label: isDefault ? '取消默认' : '设为默认',
                onClick: () => handleSetDefault(isDefault ? null : record.id),
                disabled: record.visibility === 'system' && !canManageSystem,
              },
              canEditRecord(record) && {
                key: 'edit',
                icon: <EditOutlined />,
                label: '编辑',
                onClick: () => handleOpenEdit(record),
              },
              canDeleteRecord(record) && {
                key: 'delete',
                icon: <DeleteOutlined />,
                label: '删除',
                danger: true,
                confirmTitle: '确认删除',
                confirmDescription: '删除后该模板将不再可用，已生成的记录不受影响。确定删除吗？',
                onClick: () => handleDelete(record),
              },
            ].filter(Boolean) as any}
          />
        );
      },
    },
  ];

  return (
    <div>
      <PageHeader
        title="规则模板管理"
        extra={
          <Space>
            <Button icon={<DownloadOutlined />} onClick={handleDownloadSample}>
              下载标准模板
            </Button>
            {hasPermission('testcase:create') && (
              <Button type="primary" icon={<PlusOutlined />} onClick={handleOpenCreate}>
                上传规则模板
              </Button>
            )}
          </Space>
        }
      />

      <DataTable
        rowKey="id"
        columns={columns}
        dataSource={templates}
        loading={loading}
        pagination={{ pageSize: 10 }}
      />

      <Modal
        title={modalTitle}
        open={modalVisible}
        onCancel={() => {
          setModalVisible(false);
          resetModal();
        }}
        onOk={handleSubmit}
        confirmLoading={submitting}
        okText="保存"
        cancelText="取消"
        width={520}
      >
        <Form form={form} layout="vertical">
          <Form.Item
            label="模板名称"
            name="name"
            rules={[{ required: true, message: '请输入模板名称' }]}
          >
            <Input placeholder="如：金融系统测试规范" maxLength={255} showCount />
          </Form.Item>

          <Form.Item label="描述" name="description">
            <Input.TextArea placeholder="简要描述该模板的适用范围" rows={3} maxLength={500} showCount />
          </Form.Item>

          <Form.Item
            label="可见性"
            name="visibility"
            initialValue="private"
            rules={[{ required: true }]}
          >
            <Radio.Group>
              <Radio.Button value="private">私有</Radio.Button>
              <Radio.Button value="public">公开</Radio.Button>
              {canManageSystem && <Radio.Button value="system">系统</Radio.Button>}
            </Radio.Group>
            <div style={{ marginTop: 4, color: '#6b7280', fontSize: 12 }}>
              私有：仅自己可见可用；公开：所有用户可见可用
              {canManageSystem && '；系统：所有用户可用，仅具备管理系统模板权限者可管理'}
            </div>
          </Form.Item>

          <Form.Item
            label="模板文件"
            required={!editingId}
            extra="仅支持 .md / .markdown，大小不超过 5MB"
          >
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
              accept=".md,.markdown"
            >
              <Button icon={<UploadOutlined />}>
                {file ? file.name : editingId ? '重新上传（可选）' : '选择文件'}
              </Button>
            </Upload>
          </Form.Item>
        </Form>
      </Modal>

      <Drawer
        title={`在线预览：${previewName}`}
        placement="right"
        open={previewVisible}
        onClose={() => setPreviewVisible(false)}
        width={drawerWidth}
        closable
        maskClosable
        styles={{
          body: { padding: 0, position: 'relative' },
        }}
      >
        <div
          style={{
            position: 'absolute',
            left: 0,
            top: 0,
            bottom: 0,
            width: 6,
            cursor: 'ew-resize',
            zIndex: 10,
            background: 'transparent',
          }}
          onMouseDown={startResize}
          title="拖拽调整宽度"
        />
        <div
          className="markdown-body"
          style={{
            height: '100%',
            overflow: 'auto',
            padding: 24,
            paddingLeft: 30,
            background: '#fff',
          }}
        >
          <ReactMarkdown>{previewContent}</ReactMarkdown>
        </div>
      </Drawer>
    </div>
  );
}
