import { useState, useEffect, useCallback, useRef } from 'react';
import {
  Button, Modal, Form, Input, Select, Tag, message, Drawer,
} from 'antd';
import {
  DeleteOutlined, EditOutlined, EyeOutlined, PlusOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import ReactMarkdown from 'react-markdown';
import { useAuthStore } from '@/stores/authStore';
import {
  getSkills, createSkill, updateSkill, deleteSkill,
} from '@/api/skill';
import PageHeader from '@/components/PageHeader';
import DataTable from '@/components/DataTable';
import ActionButtonGroup from '@/components/ActionButtonGroup';
import StatusTag from '@/components/StatusTag';

const categoryMap: Record<string, string> = {
  general: '通用',
  api: '接口',
  ui: 'UI',
  security: '权限安全',
  performance: '性能',
};

const categoryOptions = [
  { label: '通用', value: 'general' },
  { label: '接口', value: 'api' },
  { label: 'UI', value: 'ui' },
  { label: '权限安全', value: 'security' },
  { label: '性能', value: 'performance' },
];

const activeMapping: Record<string, { text: string; color: string }> = {
  true: { text: '启用', color: 'success' },
  false: { text: '停用', color: 'default' },
};

const typeMapping: Record<string, { text: string; color: string }> = {
  true: { text: '系统', color: 'processing' },
  false: { text: '自定义', color: 'default' },
};

const DRAWER_MIN_WIDTH = 400;
const DRAWER_MAX_WIDTH = 1200;
const DRAWER_DEFAULT_WIDTH = 600;

export default function SkillManage() {
  const [skills, setSkills] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalVisible, setModalVisible] = useState(false);
  const [modalTitle, setModalTitle] = useState('新建测试技能');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form] = Form.useForm();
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
  const canCreate = hasPermission('testcase:create');
  const canUpdate = hasPermission('testcase:update');
  const canDelete = hasPermission('testcase:delete');

  const fetchSkills = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getSkills({ limit: 200 });
      setSkills(res.items || []);
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '获取技能列表失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSkills();
  }, [fetchSkills]);

  const resetModal = () => {
    form.resetFields();
    setEditingId(null);
    setModalTitle('新建测试技能');
  };

  const handleOpenCreate = () => {
    resetModal();
    setModalVisible(true);
  };

  const handleOpenEdit = (record: any) => {
    setEditingId(record.id);
    setModalTitle('编辑测试技能');
    form.setFieldsValue({
      name: record.name,
      description: record.description,
      category: record.category,
      content: record.content,
    });
    setModalVisible(true);
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    setSubmitting(true);
    try {
      if (editingId) {
        await updateSkill(editingId, values);
        message.success('更新成功');
      } else {
        await createSkill(values);
        message.success('创建成功');
      }
      setModalVisible(false);
      resetModal();
      fetchSkills();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '保存失败');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await deleteSkill(id);
      message.success('删除成功');
      fetchSkills();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '删除失败');
    }
  };

  const handlePreview = (record: any) => {
    setPreviewName(record.name);
    setPreviewContent(record.content);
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
    const newWidth = Math.min(
      Math.max(startWidth + startX - e.clientX, DRAWER_MIN_WIDTH),
      DRAWER_MAX_WIDTH
    );
    setDrawerWidth(newWidth);
  };

  const stopResize = () => {
    drawerResizeRef.current.isResizing = false;
    document.removeEventListener('mousemove', handleResize);
    document.removeEventListener('mouseup', stopResize);
  };

  const columns = [
    {
      title: '名称',
      dataIndex: 'name',
      key: 'name',
    },
    {
      title: '分类',
      dataIndex: 'category',
      key: 'category',
      render: (v: string) => <Tag>{categoryMap[v] || v}</Tag>,
    },
    {
      title: '描述',
      dataIndex: 'description',
      key: 'description',
      ellipsis: true,
    },
    {
      title: '状态',
      dataIndex: 'is_active',
      key: 'is_active',
      render: (v: boolean) => <StatusTag status={String(v)} mapping={activeMapping} />,
    },
    {
      title: '类型',
      dataIndex: 'is_system',
      key: 'is_system',
      render: (v: boolean) => <StatusTag status={String(v)} mapping={typeMapping} />,
    },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      key: 'created_at',
      render: (v: string) => (v ? dayjs(v).format('YYYY-MM-DD HH:mm') : '-'),
    },
    {
      title: '操作',
      key: 'action',
      width: 160,
      render: (_: any, record: any) => (
        <ActionButtonGroup
          actions={[
            {
              key: 'preview',
              icon: <EyeOutlined />,
              label: '预览',
              onClick: () => handlePreview(record),
            },
          ]}
          moreActions={[
            {
              key: 'edit',
              icon: <EditOutlined />,
              label: '编辑',
              onClick: () => handleOpenEdit(record),
              disabled: record.is_system || !canUpdate,
            },
            {
              key: 'delete',
              icon: <DeleteOutlined />,
              label: '删除',
              danger: true,
              confirmTitle: '确认删除？',
              confirmDescription: `删除后将无法恢复「${record.name}」`,
              onClick: () => handleDelete(record.id),
              disabled: record.is_system || !canDelete,
            },
          ]}
        />
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        title="测试技能管理"
        extra={
          canCreate && (
            <Button type="primary" icon={<PlusOutlined />} onClick={handleOpenCreate}>
              新建技能
            </Button>
          )
        }
      />

      <DataTable
        rowKey="id"
        columns={columns}
        dataSource={skills}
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
        width={640}
      >
        <Form layout="vertical" form={form}>
          <Form.Item
            label="名称"
            name="name"
            rules={[{ required: true, message: '请输入技能名称' }]}
          >
            <Input placeholder="如：接口测试技能" maxLength={255} showCount />
          </Form.Item>

          <Form.Item
            label="分类"
            name="category"
            rules={[{ required: true, message: '请选择分类' }]}
            initialValue="general"
          >
            <Select options={categoryOptions} placeholder="请选择分类" />
          </Form.Item>

          <Form.Item label="描述" name="description">
            <Input.TextArea
              placeholder="简要说明该技能的适用场景"
              rows={2}
              maxLength={500}
              showCount
            />
          </Form.Item>

          <Form.Item
            label="技能内容"
            name="content"
            rules={[{ required: true, message: '请输入技能内容' }]}
          >
            <Input.TextArea
              placeholder="输入 Markdown 格式的技能策略，生成测试用例时会拼接到基础规则之后"
              rows={12}
              maxLength={10000}
              showCount
            />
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
          <ReactMarkdown>{previewContent || '无内容'}</ReactMarkdown>
        </div>
      </Drawer>
    </div>
  );
}
