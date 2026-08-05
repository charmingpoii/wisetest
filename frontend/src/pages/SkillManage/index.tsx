import { useCallback, useEffect, useState } from 'react';
import {
  Button,
  Checkbox,
  Drawer,
  Dropdown,
  Form,
  Grid,
  Input,
  InputNumber,
  Radio,
  Select,
  Space,
  Spin,
  Switch,
  Tag,
  Tooltip,
  message,
} from 'antd';
import {
  CopyOutlined,
  DeleteOutlined,
  DownloadOutlined,
  EditOutlined,
  EyeOutlined,
  InfoCircleOutlined,
  PlusOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';

import { createSkill, deleteSkill, downloadSkillTemplate, getSkillDetail, getSkills, updateSkill } from '@/api/skill';
import ActionButtonGroup from '@/components/ActionButtonGroup';
import DataTable from '@/components/DataTable';
import MarkdownEditor from '@/components/MarkdownEditor';
import PageHeader from '@/components/PageHeader';
import StatusTag from '@/components/StatusTag';
import VisibilityRadio from '@/components/VisibilityRadio';
import { confirmDiscardChanges, useUnsavedChanges } from '@/components/Workspace/context';
import { useAuthStore } from '@/stores/authStore';

const categoryMap: Record<string, string> = {
  general: '通用',
  api: '接口',
  ui: 'UI',
  security: '权限安全',
  performance: '性能',
};

const categoryOptions = Object.entries(categoryMap).map(([value, label]) => ({ value, label }));
const skillCheckOptions = [
  { label: 'Happy Path', value: 'happy_path' }, { label: 'Negative Path', value: 'negative_path' },
  { label: 'Edge Cases', value: 'edge_cases' }, { label: '状态流转', value: 'state_flow' },
  { label: 'HTTP 契约', value: 'http_contract' }, { label: '鉴权', value: 'authentication' },
  { label: '参数校验', value: 'parameter_validation' }, { label: '幂等性', value: 'idempotency' },
  { label: '响应结构', value: 'response_structure' }, { label: 'UI 交互', value: 'ui_interaction' },
  { label: '访问控制', value: 'access_control' },
];
const defaultSkillSettings = { priority: 100, modules: [], keywords: [], scene_types: ['general'], checks: ['happy_path', 'negative_path', 'edge_cases', 'state_flow'], retrieval_enabled: true, top_k: 8, query_suffixes: [] };
const toSkillSettings = (config: any) => config ? ({ priority: config.priority ?? 100, modules: config.match?.modules || [], keywords: config.match?.keywords || [], scene_types: config.match?.scene_types || ['general'], checks: (config.checks || []).filter((check: any) => check.required).map((check: any) => check.check_id), retrieval_enabled: config.retrieval?.enabled ?? true, top_k: config.retrieval?.top_k || 8, query_suffixes: config.retrieval?.query_suffixes || [] }) : defaultSkillSettings;
const skillCheckCatalog: Record<string, any> = {
  happy_path: { apply_when: 'always', params: {} },
  negative_path: { apply_when: 'always', params: { categories: ['invalid_input', 'permission_error', 'business_conflict', 'duplicate_submission', 'network_interruption'] } },
  edge_cases: { apply_when: 'has_input_or_resource_limit', params: { categories: ['empty', 'min_length', 'max_length', 'zero', 'negative', 'very_large', 'concurrency', 'resource_exhaustion'] } },
  state_flow: { apply_when: 'has_state_change', params: { require_normal_flow: true, illegal_transitions: 1 } },
  http_contract: { apply_when: 'always', params: {} }, authentication: { apply_when: 'has_auth_or_roles', params: {} },
  parameter_validation: { apply_when: 'has_classifiable_input', params: {} }, idempotency: { apply_when: 'always', params: {} },
  response_structure: { apply_when: 'always', params: {} }, ui_interaction: { apply_when: 'always', params: {} },
  access_control: { apply_when: 'has_auth_or_roles', params: {} },
};
const buildSkillConfig = (settings: any, category: string) => ({
  version: 1, category, priority: settings.priority,
  match: { modules: settings.modules || [], keywords: settings.keywords || [], scene_types: settings.scene_types || [], predicates: [] },
  checks: settings.checks.map((checkId: string) => ({ check_id: checkId, required: true, ...skillCheckCatalog[checkId] })),
  retrieval: { enabled: settings.retrieval_enabled, top_k: settings.top_k, query_suffixes: settings.query_suffixes || [] },
});
const purposeMap: Record<string, string> = {
  testcase: '测试用例',
  api_automation: '接口自动化',
  both: '两者',
};
const visibilityDescription: Record<string, string> = {
  private: '仅创建者和超级管理员可见、使用和维护',
  public: '所有用户可见可用，仅创建者和超级管理员维护',
  system: '所有用户可见可用，具有系统技能管理权限者维护',
};
const activeMapping: Record<string, { text: string; color: string }> = {
  true: { text: '启用', color: 'success' },
  false: { text: '停用', color: 'default' },
};

type DrawerIntent = 'create' | 'edit' | 'copy' | 'preview';

export default function SkillManage() {
  const [skills, setSkills] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerIntent, setDrawerIntent] = useState<DrawerIntent>('create');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formDirty, setFormDirty] = useState(false);
  const [form] = Form.useForm();
  const screens = Grid.useBreakpoint();

  const { hasPermission, user } = useAuthStore();
  const canCreate = hasPermission('testcase:create');
  const canUpdate = hasPermission('testcase:update');
  const canDelete = hasPermission('testcase:delete');
  const canManageSystem = hasPermission('skill:manage_system');
  const isPreview = drawerIntent === 'preview';
  useUnsavedChanges(drawerOpen && !isPreview && formDirty);

  const fetchSkills = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getSkills({ scope: 'all', limit: 200 });
      setSkills(res.items || []);
    } catch (error: any) {
      message.error(error?.response?.data?.detail || '获取技能列表失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSkills();
  }, [fetchSkills]);

  const closeDrawer = () => {
    setDrawerOpen(false);
    setEditingId(null);
    setFormDirty(false);
    form.resetFields();
  };

  const requestCloseDrawer = async () => {
    if (formDirty && !isPreview && !(await confirmDiscardChanges('当前技能内容将被清空。'))) return;
    closeDrawer();
  };

  const openCreate = () => {
    setDrawerIntent('create');
    setEditingId(null);
    setFormDirty(false);
    form.resetFields();
    form.setFieldsValue({
      category: 'general',
      purpose: 'testcase',
      visibility: 'private',
      content: '',
      execution_settings: defaultSkillSettings,
    });
    setDrawerOpen(true);
  };

  const openFromDetail = async (record: any, intent: Exclude<DrawerIntent, 'create'>) => {
    setDrawerIntent(intent);
    setEditingId(intent === 'edit' ? record.id : null);
    setDrawerOpen(true);
    setDetailLoading(true);
    setFormDirty(false);
    form.resetFields();
    try {
      const detail = await getSkillDetail(record.id);
      form.setFieldsValue({
        name: intent === 'copy' ? `${detail.name} 副本` : detail.name,
        description: detail.description ?? '',
        category: detail.category,
        purpose: detail.purpose || 'testcase',
        visibility: intent === 'copy' ? 'private' : detail.visibility,
        content: detail.content || '',
        execution_settings: toSkillSettings(detail.execution_config),
      });
    } catch (error: any) {
      message.error(error?.response?.data?.detail || '加载技能详情失败');
      closeDrawer();
    } finally {
      setDetailLoading(false);
    }
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    const visibility = form.getFieldValue('visibility');
    if (visibility === 'system' && !canManageSystem) {
      message.warning('无权创建或修改系统级技能');
      return;
    }
    setSubmitting(true);
    try {
      const payload = {
        name: values.name,
        description: values.description ?? '',
        category: values.category,
        purpose: values.purpose,
        visibility,
        content: values.content,
        executionConfig: buildSkillConfig(values.execution_settings, values.category),
      };
      if (drawerIntent === 'edit' && editingId) {
        await updateSkill(editingId, payload);
        message.success('更新成功');
      } else {
        await createSkill(payload);
        message.success(drawerIntent === 'copy' ? '副本已创建' : '创建成功');
      }
      closeDrawer();
      await fetchSkills();
    } catch (error: any) {
      message.error(error?.response?.data?.detail || '保存失败');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDownloadTemplate = async (category: 'general' | 'api' | 'ui' | 'security') => {
    try {
      const blob = await downloadSkillTemplate(category);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `testcase-skill-${category}.md`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (error: any) {
      message.error(error?.response?.data?.detail || '下载技能模板失败');
    }
  };

  const canMaintain = (record: any) => {
    if (record.is_builtin) return false;
    if (record.visibility === 'system') return canManageSystem;
    return Boolean(user?.is_superuser || record.created_by === user?.id);
  };

  const handleDelete = async (record: any) => {
    try {
      await deleteSkill(record.id);
      message.success('删除成功');
      await fetchSkills();
    } catch (error: any) {
      message.error(error?.response?.data?.detail || '删除失败');
    }
  };

  const columns = [
    {
      title: '名称',
      dataIndex: 'name',
      key: 'name',
      render: (value: string, record: any) => (
        <Space>{value}{record.is_builtin && <Tag>内置</Tag>}</Space>
      ),
    },
    {
      title: '分类',
      dataIndex: 'category',
      key: 'category',
      width: 110,
      render: (value: string) => <Tag>{categoryMap[value] || value}</Tag>,
    },
    {
      title: '用途',
      dataIndex: 'purpose',
      key: 'purpose',
      width: 110,
      render: (value: string) => <Tag>{purposeMap[value] || value}</Tag>,
    },
    { title: '描述', dataIndex: 'description', key: 'description', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'is_active',
      key: 'is_active',
      width: 90,
      render: (value: boolean) => <StatusTag status={String(value)} mapping={activeMapping} />,
    },
    {
      title: (
        <Tooltip title="系统资源所有用户可用；公开资源所有用户可用；私有资源仅创建者和超级管理员可用">
          <Space size={4}>可见性<InfoCircleOutlined /></Space>
        </Tooltip>
      ),
      dataIndex: 'visibility',
      key: 'visibility',
      width: 110,
      render: (value: string) => (
        <Tooltip title={visibilityDescription[value]}>
          <StatusTag status={value} />
        </Tooltip>
      ),
    },
    {
      title: '更新时间',
      dataIndex: 'updated_at',
      key: 'updated_at',
      width: 170,
      render: (value: string) => (value ? dayjs(value).format('YYYY-MM-DD HH:mm') : '-'),
    },
    {
      title: '操作',
      key: 'action',
      width: 150,
      render: (_: unknown, record: any) => (
        <ActionButtonGroup
          actions={[
            {
              key: 'preview',
              icon: <EyeOutlined />,
              label: '预览',
              onClick: () => openFromDetail(record, 'preview'),
            },
            record.is_builtin ? {
              key: 'copy',
              icon: <CopyOutlined />,
              label: '复制并编辑',
              onClick: () => openFromDetail(record, 'copy'),
              disabled: !canCreate,
            } : {
              key: 'edit',
              icon: <EditOutlined />,
              label: '编辑',
              onClick: () => openFromDetail(record, 'edit'),
              disabled: !canUpdate || !canMaintain(record),
            },
          ]}
          moreActions={[
            !record.is_builtin && {
              key: 'delete',
              icon: <DeleteOutlined />,
              label: '删除',
              danger: true,
              confirmTitle: '确认删除',
              confirmDescription: `删除后将无法继续使用「${record.name}」。`,
              onClick: () => handleDelete(record),
              disabled: !canDelete || !canMaintain(record),
            },
          ].filter(Boolean) as any}
        />
      ),
    },
  ];

  const drawerTitle = {
    create: '新建测试技能',
    edit: '编辑测试技能',
    copy: '复制并编辑测试技能',
    preview: '预览测试技能',
  }[drawerIntent];

  return (
    <div>
      <PageHeader
        title="测试技能管理"
        extra={(
          <Space>
            <Dropdown menu={{ items: [
              { key: 'general', label: '通用测试技能' },
              { key: 'api', label: '接口测试技能' },
              { key: 'ui', label: 'UI 测试技能' },
              { key: 'security', label: '权限安全测试技能' },
            ], onClick: ({ key }) => handleDownloadTemplate(key as 'general' | 'api' | 'ui' | 'security') }}>
              <Button icon={<DownloadOutlined />}>下载技能模板</Button>
            </Dropdown>
            {canCreate && (
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
                新建技能
              </Button>
            )}
          </Space>
        )}
      />

      <DataTable
        rowKey="id"
        columns={columns}
        dataSource={skills}
        loading={loading}
        pagination={{ pageSize: 10 }}
      />

      <Drawer
        title={drawerTitle}
        placement="right"
        width={screens.md ? 920 : '100%'}
        open={drawerOpen}
        onClose={requestCloseDrawer}
        forceRender
        footer={
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
            <Button onClick={requestCloseDrawer}>{isPreview ? '关闭' : '取消'}</Button>
            {!isPreview && (
              <Button type="primary" loading={submitting} onClick={handleSubmit}>
                保存
              </Button>
            )}
          </div>
        }
      >
        <Spin spinning={detailLoading}>
          <Form form={form} layout="vertical" disabled={isPreview} onValuesChange={() => setFormDirty(true)}>
            <Form.Item
              label="名称"
              name="name"
              rules={[{ required: true, message: '请输入技能名称' }]}
            >
              <Input maxLength={255} showCount placeholder="如：接口鉴权测试技能" />
            </Form.Item>

            <h3>执行配置</h3>
            <Form.Item label="优先级（数值越大越优先）" name={['execution_settings', 'priority']}><InputNumber min={0} max={1000} /></Form.Item>
            <Form.Item label="匹配模块" name={['execution_settings', 'modules']}><Select mode="tags" tokenSeparators={[',']} /></Form.Item>
            <Form.Item label="匹配关键词" name={['execution_settings', 'keywords']}><Select mode="tags" tokenSeparators={[',']} /></Form.Item>
            <Form.Item label="场景类型" name={['execution_settings', 'scene_types']}><Select mode="tags" tokenSeparators={[',']} /></Form.Item>
            <Form.Item label="必测项" name={['execution_settings', 'checks']} rules={[{ required: true, message: '至少选择一个必测项' }]}><Checkbox.Group options={skillCheckOptions} /></Form.Item>
            <Space size="large" align="start">
              <Form.Item label="启用检索" name={['execution_settings', 'retrieval_enabled']} valuePropName="checked"><Switch /></Form.Item>
              <Form.Item label="检索条数上限" name={['execution_settings', 'top_k']}><InputNumber min={1} max={20} /></Form.Item>
            </Space>
            <Form.Item label="附加查询词" name={['execution_settings', 'query_suffixes']}><Select mode="tags" tokenSeparators={[',']} /></Form.Item>

            <Form.Item
              label="分类"
              name="category"
              rules={[{ required: true, message: '请选择分类' }]}
            >
              <Select options={categoryOptions} />
            </Form.Item>

            <Form.Item label="描述" name="description">
              <Input.TextArea rows={2} maxLength={500} showCount placeholder="简要说明适用场景" />
            </Form.Item>

            <Form.Item
              label="用途"
              name="purpose"
              rules={[{ required: true, message: '请选择用途' }]}
            >
              <Radio.Group
                optionType="button"
                buttonStyle="solid"
                options={[
                  { label: '测试用例', value: 'testcase' },
                  { label: '接口自动化', value: 'api_automation' },
                  { label: '两者', value: 'both' },
                ]}
              />
            </Form.Item>

            <Form.Item
              label="可见性"
              name="visibility"
              rules={[{ required: true, message: '请选择可见性' }]}
              extra="私有资源仅创建者和超级管理员可用；公开资源所有用户可用；系统资源由系统技能管理员维护。"
            >
              <VisibilityRadio canManageSystem={canManageSystem} />
            </Form.Item>

            <Form.Item
              label="技能内容"
              name="content"
              rules={isPreview ? [] : [{ required: true, message: '请输入技能内容' }]}
            >
              <MarkdownEditor
                maxLength={10000}
                defaultMode={isPreview ? 'preview' : 'edit'}
                readOnly={isPreview}
                placeholder="输入 Markdown 格式的技能策略"
              />
            </Form.Item>
          </Form>
        </Spin>
      </Drawer>
    </div>
  );
}
