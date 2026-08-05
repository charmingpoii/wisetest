import { useCallback, useEffect, useState } from 'react';
import {
  Button,
  Checkbox,
  Drawer,
  Form,
  Grid,
  Input,
  InputNumber,
  Radio,
  Select,
  Segmented,
  Space,
  Spin,
  Tag,
  Tooltip,
  Upload,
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
  StarFilled,
  StarOutlined,
  UploadOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';

import {
  createRuleTemplate,
  deleteRuleTemplate,
  getMyDefaultTemplate,
  getRuleTemplateDetail,
  getRuleTemplates,
  setDefaultTemplate,
  updateRuleTemplate,
} from '@/api/ruleTemplate';
import ActionButtonGroup from '@/components/ActionButtonGroup';
import DataTable from '@/components/DataTable';
import MarkdownEditor from '@/components/MarkdownEditor';
import PageHeader from '@/components/PageHeader';
import StatusTag from '@/components/StatusTag';
import VisibilityRadio from '@/components/VisibilityRadio';
import { confirmDiscardChanges, useUnsavedChanges } from '@/components/Workspace/context';
import { useAuthStore } from '@/stores/authStore';

const visibilityMap: Record<string, { text: string; color: string; desc: string }> = {
  system: { text: '系统', color: 'processing', desc: '所有用户可见可用，具有系统规则管理权限者维护' },
  public: { text: '公开', color: 'success', desc: '所有用户可见可用，仅创建者和超级管理员维护' },
  private: { text: '私有', color: 'default', desc: '仅创建者和超级管理员可见、使用和维护' },
};

const visibilityMapping = Object.fromEntries(
  Object.entries(visibilityMap).map(([key, value]) => [key, { text: value.text, color: value.color }])
);

const purposeMap: Record<string, string> = {
  testcase: '测试用例',
  api_automation: '接口自动化',
  both: '两者',
};

const ruleMethodOptions = [
  { label: '边界值', value: 'boundary_value' },
  { label: '等价类', value: 'equivalence_partition' },
  { label: '状态迁移', value: 'state_transition' },
  { label: '最小组合', value: 'minimal_combination' },
];
const defaultRuleSettings = {
  count_mode: 'adaptive', per_scene: 1, total: 10, max_extra_per_scene: 2, max_steps: 5,
  methodologies: ruleMethodOptions.map((option) => option.value),
  required_coverage: ['functional', 'positive', 'negative'],
  allowed_priorities: ['high', 'medium', 'low'],
};
const toRuleSettings = (config: any) => config ? ({
  count_mode: config.count_policy?.mode || 'adaptive',
  per_scene: config.count_policy?.per_scene || 1,
  total: config.count_policy?.total || 10,
  max_extra_per_scene: config.count_policy?.max_extra_per_scene ?? 2,
  max_steps: config.output?.max_steps || 5,
  methodologies: (config.methodologies || []).filter((item: any) => item.enabled).map((item: any) => item.method_id),
  required_coverage: config.coverage?.required || defaultRuleSettings.required_coverage,
  allowed_priorities: config.output?.allowed_priorities || defaultRuleSettings.allowed_priorities,
}) : defaultRuleSettings;
const buildRuleConfig = (settings: any) => ({
  version: 1,
  count_policy: { mode: settings.count_mode, per_scene: settings.count_mode === 'fixed_per_scene' ? settings.per_scene : null, total: settings.count_mode === 'fixed_total' ? settings.total : null, max_extra_per_scene: settings.max_extra_per_scene },
  methodologies: [
    { method_id: 'boundary_value', apply_when: 'has_boundary_input', params: { max_target_fields: 1, include_min: true, include_max: true } },
    { method_id: 'equivalence_partition', apply_when: 'has_classifiable_input', params: { valid_representatives_per_class: 1, invalid_representatives_per_class: 1 } },
    { method_id: 'state_transition', apply_when: 'has_state_change', params: { normal_paths: 1, illegal_paths: 1 } },
    { method_id: 'minimal_combination', apply_when: 'has_multiple_independent_factors', params: { strategy: 'pairwise' } },
  ].map((item) => ({ ...item, enabled: settings.methodologies.includes(item.method_id) })),
  coverage: { required: settings.required_coverage, conditional: [{ dimension_id: 'boundary', apply_when: 'has_boundary_input' }, { dimension_id: 'permission', apply_when: 'has_auth_or_roles' }, { dimension_id: 'state_transition', apply_when: 'has_state_change' }], optional: ['compatibility', 'performance', 'data_consistency'] },
  output: { max_steps: settings.max_steps, deduplicate: true, dedup_threshold: 0.72, required_fields: ['requirement', 'module', 'title', 'case_type', 'priority', 'precondition', 'owner', 'steps', 'expected_result', 'test_data', 'scene_index'], optional_fields: [], allowed_priorities: settings.allowed_priorities, forbid_vague_expected_results: true },
  model: { temperature: 0.2 }, failure_policy: { max_retries: 2, exact_count_failure: 'partial_failed' },
});

const SAMPLE_DOWNLOAD_URL = '/api/rule-templates/sample';
type DrawerIntent = 'create' | 'edit' | 'copy' | 'preview';
type SourceMode = 'content' | 'file';

export default function RuleTemplateManage() {
  const [templates, setTemplates] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [defaultTemplateId, setDefaultTemplateId] = useState<number | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerIntent, setDrawerIntent] = useState<DrawerIntent>('create');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [sourceMode, setSourceMode] = useState<SourceMode>('content');
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [formDirty, setFormDirty] = useState(false);
  const [form] = Form.useForm();
  const screens = Grid.useBreakpoint();

  const { hasPermission, user } = useAuthStore();
  const canCreate = hasPermission('testcase:create');
  const canUpdate = hasPermission('testcase:update');
  const canDelete = hasPermission('testcase:delete');
  const canManageSystem = hasPermission('rule_template:manage_system');
  const isPreview = drawerIntent === 'preview';
  useUnsavedChanges(drawerOpen && !isPreview && formDirty);

  const fetchTemplates = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getRuleTemplates({ scope: 'all', limit: 100 });
      setTemplates(res.items || []);
    } catch (error: any) {
      message.error(error?.response?.data?.detail || '获取模板列表失败');
    } finally {
      setLoading(false);
    }
  }, []);

  const fetchDefaultTemplate = useCallback(async () => {
    try {
      const res = await getMyDefaultTemplate();
      setDefaultTemplateId(res?.id || null);
    } catch {
      setDefaultTemplateId(null);
    }
  }, []);

  useEffect(() => {
    fetchTemplates();
    fetchDefaultTemplate();
  }, [fetchTemplates, fetchDefaultTemplate]);

  const closeDrawer = () => {
    setDrawerOpen(false);
    setEditingId(null);
    setFile(null);
    setFormDirty(false);
    form.resetFields();
  };

  const requestCloseDrawer = async () => {
    if (formDirty && !isPreview && !(await confirmDiscardChanges('当前规则模板内容将被清空。'))) return;
    closeDrawer();
  };

  const openCreate = () => {
    setDrawerIntent('create');
    setEditingId(null);
    setSourceMode('content');
    setFile(null);
    setFormDirty(false);
    form.resetFields();
    form.setFieldsValue({ visibility: 'private', purpose: 'testcase', content: '', execution_settings: defaultRuleSettings });
    setDrawerOpen(true);
  };

  const openFromDetail = async (record: any, intent: Exclude<DrawerIntent, 'create'>) => {
    setDrawerIntent(intent);
    setEditingId(intent === 'edit' ? record.id : null);
    setSourceMode('content');
    setFile(null);
    setDrawerOpen(true);
    setDetailLoading(true);
    setFormDirty(false);
    form.resetFields();
    try {
      const detail = await getRuleTemplateDetail(record.id);
      form.setFieldsValue({
        name: intent === 'copy' ? `${detail.name} 副本` : detail.name,
        description: detail.description ?? '',
        visibility: intent === 'copy' ? 'private' : detail.visibility,
        purpose: detail.purpose || 'testcase',
        content: detail.content || '',
        execution_settings: toRuleSettings(detail.execution_config),
      });
    } catch (error: any) {
      message.error(error?.response?.data?.detail || '加载模板详情失败');
      closeDrawer();
    } finally {
      setDetailLoading(false);
    }
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    const visibility = form.getFieldValue('visibility');
    if (visibility === 'system' && !canManageSystem) {
      message.warning('无权创建或修改系统级模板');
      return;
    }
    if (sourceMode === 'file' && !file && drawerIntent !== 'edit') {
      message.warning('请选择 Markdown 文件');
      return;
    }

    setSubmitting(true);
    try {
      const common = {
        name: values.name,
        description: values.description ?? '',
        visibility,
        purpose: values.purpose,
      };
      if (drawerIntent === 'edit' && editingId) {
        await updateRuleTemplate(editingId, {
          ...common,
          file: sourceMode === 'file' ? file || undefined : undefined,
          content: sourceMode === 'content' ? values.content : undefined,
          executionConfig: buildRuleConfig(values.execution_settings),
        });
        message.success('更新成功');
      } else {
        await createRuleTemplate({
          ...common,
          file: sourceMode === 'file' ? file || undefined : undefined,
          content: sourceMode === 'content' ? values.content : undefined,
          executionConfig: buildRuleConfig(values.execution_settings),
        });
        message.success(drawerIntent === 'copy' ? '副本已创建' : '创建成功');
      }
      closeDrawer();
      await fetchTemplates();
    } catch (error: any) {
      message.error(error?.response?.data?.detail || '保存失败');
    } finally {
      setSubmitting(false);
    }
  };

  const canMaintain = (record: any) => {
    if (record.is_builtin) return false;
    if (record.visibility === 'system') return canManageSystem;
    return Boolean(user?.is_superuser || record.created_by === user?.id);
  };

  const handleDelete = async (record: any) => {
    try {
      await deleteRuleTemplate(record.id);
      message.success('删除成功');
      if (defaultTemplateId === record.id) setDefaultTemplateId(null);
      await fetchTemplates();
    } catch (error: any) {
      message.error(error?.response?.data?.detail || '删除失败');
    }
  };

  const handleSetDefault = async (id: number | null) => {
    try {
      await setDefaultTemplate(id);
      setDefaultTemplateId(id);
      message.success(id ? '已设为默认模板' : '已取消默认模板');
    } catch (error: any) {
      message.error(error?.response?.data?.detail || '设置失败');
    }
  };

  const columns = [
    {
      title: '名称',
      dataIndex: 'name',
      key: 'name',
      render: (text: string, record: any) => (
        <Space>
          {text}
          {record.is_builtin && <Tag>内置</Tag>}
          {record.id === defaultTemplateId && <Tag color="warning">默认</Tag>}
        </Space>
      ),
    },
    {
      title: '用途',
      dataIndex: 'purpose',
      key: 'purpose',
      width: 110,
      render: (value: string) => <Tag>{purposeMap[value] || value}</Tag>,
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
        <Tooltip title={visibilityMap[value]?.desc}>
          <StatusTag status={value} mapping={visibilityMapping} />
        </Tooltip>
      ),
    },
    { title: '描述', dataIndex: 'description', key: 'description', ellipsis: true },
    {
      title: '文件大小',
      dataIndex: 'file_size',
      key: 'file_size',
      width: 100,
      render: (value: number) => `${(value / 1024).toFixed(1)} KB`,
    },
    {
      title: '更新时间',
      dataIndex: 'updated_at',
      key: 'updated_at',
      width: 170,
      render: (value: string) => (value ? dayjs(value).format('YYYY-MM-DD HH:mm:ss') : '-'),
    },
    {
      title: '操作',
      key: 'action',
      width: 160,
      render: (_: unknown, record: any) => {
        const isDefault = record.id === defaultTemplateId;
        return (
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
              {
                key: 'default',
                icon: isDefault ? <StarFilled /> : <StarOutlined />,
                label: isDefault ? '取消默认' : '设为默认',
                onClick: () => handleSetDefault(isDefault ? null : record.id),
                disabled: !canUpdate,
              },
              !record.is_builtin && {
                key: 'delete',
                icon: <DeleteOutlined />,
                label: '删除',
                danger: true,
                confirmTitle: '确认删除',
                confirmDescription: '删除后该模板将不再可用，已生成结果不受影响。',
                onClick: () => handleDelete(record),
                disabled: !canDelete || !canMaintain(record),
              },
            ].filter(Boolean) as any}
          />
        );
      },
    },
  ];

  const drawerTitle = {
    create: '新建规则模板',
    edit: '编辑规则模板',
    copy: '复制并编辑规则模板',
    preview: '预览规则模板',
  }[drawerIntent];

  return (
    <div>
      <PageHeader
        title="规则模板管理"
        extra={
          <Space>
            <Button
              icon={<DownloadOutlined />}
              href={SAMPLE_DOWNLOAD_URL}
              download="ai_test_case_rules_sample.md"
            >
              下载标准模板
            </Button>
            {canCreate && (
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
                新建规则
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
              label="模板名称"
              name="name"
              rules={[{ required: true, message: '请输入模板名称' }]}
            >
              <Input maxLength={255} showCount placeholder="如：金融系统测试规范" />
            </Form.Item>

            <h3>执行配置</h3>
            <Form.Item label="数量模式" name={['execution_settings', 'count_mode']}>
              <Select options={[{ label: '自适应', value: 'adaptive' }, { label: '每测试点一条', value: 'one_per_scene' }, { label: '固定每测试点', value: 'fixed_per_scene' }, { label: '固定总数', value: 'fixed_total' }]} />
            </Form.Item>
            <Form.Item noStyle shouldUpdate={(prev, next) => prev.execution_settings?.count_mode !== next.execution_settings?.count_mode}>
              {({ getFieldValue }) => getFieldValue(['execution_settings', 'count_mode']) === 'fixed_per_scene' ? <Form.Item label="每测试点数量" name={['execution_settings', 'per_scene']}><InputNumber min={1} max={50} /></Form.Item> : getFieldValue(['execution_settings', 'count_mode']) === 'fixed_total' ? <Form.Item label="总数量" name={['execution_settings', 'total']}><InputNumber min={1} max={5000} precision={0} /></Form.Item> : null}
            </Form.Item>
            <Form.Item
              label="单场景最多增量"
              name={['execution_settings', 'max_extra_per_scene']}
              tooltip="Planner 为满足已激活必测约束可在基础数量上增加的最大用例数"
            >
              <InputNumber min={0} max={20} precision={0} />
            </Form.Item>
            <Form.Item label="测试方法论" name={['execution_settings', 'methodologies']}><Checkbox.Group options={ruleMethodOptions} /></Form.Item>
            <Form.Item label="必需覆盖" name={['execution_settings', 'required_coverage']}><Checkbox.Group options={[{ label: '功能', value: 'functional' }, { label: '正向', value: 'positive' }, { label: '负向', value: 'negative' }]} /></Form.Item>
            <Form.Item label="最大步骤数" name={['execution_settings', 'max_steps']}><InputNumber min={1} max={20} /></Form.Item>
            <Form.Item label="优先级" name={['execution_settings', 'allowed_priorities']}><Checkbox.Group options={[{ label: '高', value: 'high' }, { label: '中', value: 'medium' }, { label: '低', value: 'low' }]} /></Form.Item>

            <Form.Item label="描述" name="description">
              <Input.TextArea rows={2} maxLength={500} showCount placeholder="简要描述适用范围" />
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
              extra="私有资源仅创建者和超级管理员可用；公开资源所有用户可用；系统资源由系统规则管理员维护。"
            >
              <VisibilityRadio canManageSystem={canManageSystem} />
            </Form.Item>

            {!isPreview && (
              <Form.Item label="内容来源">
                <Segmented
                  value={sourceMode}
                  onChange={(value) => {
                    setSourceMode(value as SourceMode);
                    setFormDirty(true);
                  }}
                  options={[
                    { label: '在线编辑', value: 'content' },
                    { label: '上传文件', value: 'file' },
                  ]}
                />
              </Form.Item>
            )}

            {sourceMode === 'file' && !isPreview ? (
              <Form.Item
                label="Markdown 文件"
                required={drawerIntent !== 'edit'}
                extra="仅支持 .md / .markdown，内容上限 50KB；编辑时不选择文件则保留原内容。"
              >
                <Upload
                  beforeUpload={(selected) => {
                    setFile(selected);
                    setFormDirty(true);
                    return false;
                  }}
                  onRemove={() => {
                    setFile(null);
                    setFormDirty(true);
                    return true;
                  }}
                  maxCount={1}
                  accept=".md,.markdown"
                >
                  <Button icon={<UploadOutlined />}>{file ? file.name : '选择文件'}</Button>
                </Upload>
              </Form.Item>
            ) : (
              <Form.Item
                label="规则内容"
                name="content"
                rules={isPreview ? [] : [{ required: true, message: '请输入规则内容' }]}
              >
                <MarkdownEditor
                  maxLength={50 * 1024}
                  defaultMode={isPreview ? 'preview' : 'edit'}
                  readOnly={isPreview}
                  placeholder="输入 Markdown 格式的测试生成规则"
                />
              </Form.Item>
            )}
          </Form>
        </Spin>
      </Drawer>
    </div>
  );
}
