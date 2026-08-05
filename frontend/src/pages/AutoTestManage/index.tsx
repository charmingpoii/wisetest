import { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Checkbox,
  Collapse,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  Popconfirm,
  Progress,
  Radio,
  Result,
  Segmented,
  Select,
  Skeleton,
  Space,
  Steps,
  Tag,
  Tree,
  Typography,
  Upload,
  message,
} from 'antd';
import type { DataNode } from 'antd/es/tree';
import {
  ArrowLeftOutlined,
  CheckCircleOutlined,
  CodeOutlined,
  DeleteOutlined,
  DownloadOutlined,
  FileAddOutlined,
  FileTextOutlined,
  FolderOpenOutlined,
  ReloadOutlined,
  SearchOutlined,
  UploadOutlined,
  WarningOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';

import {
  type AuthEnvironmentConfig,
  type AutoTestProject,
  type GenerationPayload,
  type GenerationLimits,
  type GenerationVersion,
  type ManifestFile,
  type NormalizedOperation,
  createVersion,
  deleteProject,
  downloadVersion,
  getProject,
  getGenerationOptions,
  getVersion,
  listProjects,
  listVersions,
  previewVersionFile,
  regenerateVersion,
  uploadProject,
} from '@/api/autoTest';
import PageHeader from '@/components/PageHeader';
import ContentPanel from '@/components/ContentPanel';
import DataTable from '@/components/DataTable';
import PageToolbar from '@/components/PageToolbar';
import { confirmDiscardChanges, useUnsavedChanges } from '@/components/Workspace/context';
import { useAuthStore } from '@/stores/authStore';

import './index.css';

const { Dragger } = Upload;
const { Text, Title } = Typography;

const statusMap: Record<string, { text: string; color: string }> = {
  pending: { text: '等待生成', color: 'default' },
  generating: { text: '生成中', color: 'processing' },
  completed: { text: '已完成', color: 'success' },
  generated_with_warnings: { text: '已生成，有警告', color: 'warning' },
  failed: { text: '失败', color: 'error' },
};

const methodColors: Record<string, string> = {
  GET: 'blue',
  POST: 'green',
  PUT: 'orange',
  PATCH: 'gold',
  DELETE: 'red',
};

const defaultAuth: AuthEnvironmentConfig = { type: 'none' };

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function formatBytes(value?: number) {
  if (!value) return '读取中';
  if (value >= 1024 * 1024) return `${Number((value / 1024 / 1024).toFixed(1))} MB`;
  return `${Math.ceil(value / 1024)} KB`;
}

function statusTag(status?: string) {
  if (!status) return <Tag>未生成</Tag>;
  const config = statusMap[status] || { text: status, color: 'default' };
  return <Tag color={config.color}>{config.text}</Tag>;
}

function buildFileTree(files: ManifestFile[]): DataNode[] {
  type MutableNode = DataNode & { children?: MutableNode[] };
  const roots: MutableNode[] = [];
  files.forEach((file) => {
    const parts = file.path.split('/');
    let level = roots;
    parts.forEach((part, index) => {
      const isFile = index === parts.length - 1;
      const key = isFile ? file.id : `folder:${parts.slice(0, index + 1).join('/')}`;
      let node = level.find((item) => item.key === key);
      if (!node) {
        node = {
          key,
          title: part,
          icon: isFile ? <FileTextOutlined /> : <FolderOpenOutlined />,
          isLeaf: isFile,
          children: isFile ? undefined : [],
        };
        level.push(node);
      }
      if (!isFile) level = node.children || [];
    });
  });
  return roots;
}

function highlightedLine(line: string, lineIndex: number) {
  const pattern = /(#.*$)|("[^"\\]*(?:\\.[^"\\]*)*"|'[^'\\]*(?:\\.[^'\\]*)*')|\b(def|class|return|if|else|elif|for|in|import|from|as|yield|with|raise|assert|True|False|None)\b|\b(\d+(?:\.\d+)?)\b/g;
  const parts = [];
  let cursor = 0;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(line))) {
    if (match.index > cursor) parts.push(<Fragment key={`${cursor}-text`}>{line.slice(cursor, match.index)}</Fragment>);
    const className = match[1] ? 'token-comment' : match[2] ? 'token-string' : match[3] ? 'token-keyword' : 'token-number';
    parts.push(<span className={className} key={`${match.index}-${className}`}>{match[0]}</span>);
    cursor = match.index + match[0].length;
  }
  if (cursor < line.length) parts.push(<Fragment key={`${cursor}-tail`}>{line.slice(cursor)}</Fragment>);
  return <div className="code-line" key={lineIndex}><span className="line-number">{lineIndex + 1}</span><span>{parts}</span></div>;
}

function AuthFields({ value, onChange }: { value: AuthEnvironmentConfig; onChange: (value: AuthEnvironmentConfig) => void }) {
  const update = (key: keyof AuthEnvironmentConfig, next: string) => onChange({ ...value, [key]: next.toUpperCase() });
  return (
    <div className="auth-fields">
      <Radio.Group
        value={value.type}
        onChange={(event) => onChange({ type: event.target.value })}
        optionType="button"
        buttonStyle="solid"
        options={[
          { label: '无鉴权', value: 'none' },
          { label: 'Bearer', value: 'bearer' },
          { label: 'Basic', value: 'basic' },
          { label: 'API Key', value: 'api_key' },
          { label: '自定义 Header', value: 'custom_header' },
        ]}
      />
      {value.type === 'bearer' && <Input addonBefore="Token 环境变量" value={value.token_env} onChange={(event) => update('token_env', event.target.value)} placeholder="API_TOKEN" />}
      {value.type === 'basic' && (
        <div className="two-column-fields">
          <Input addonBefore="用户名变量" value={value.username_env} onChange={(event) => update('username_env', event.target.value)} placeholder="API_USERNAME" />
          <Input addonBefore="密码变量" value={value.password_env} onChange={(event) => update('password_env', event.target.value)} placeholder="API_PASSWORD" />
        </div>
      )}
      {(value.type === 'api_key' || value.type === 'custom_header') && (
        <div className="two-column-fields">
          <Input addonBefore="Header" value={value.header_name} onChange={(event) => onChange({ ...value, header_name: event.target.value })} placeholder="X-API-Key" />
          <Input
            addonBefore="值环境变量"
            value={value.type === 'api_key' ? value.api_key_env : value.header_value_env}
            onChange={(event) => update(value.type === 'api_key' ? 'api_key_env' : 'header_value_env', event.target.value)}
            placeholder="API_KEY"
          />
        </div>
      )}
    </div>
  );
}

export default function AutoTestManage() {
  const { hasPermission } = useAuthStore();
  const [projects, setProjects] = useState<AutoTestProject[]>([]);
  const [loading, setLoading] = useState(false);
  const [view, setView] = useState<'list' | 'create'>('list');
  const [step, setStep] = useState(0);
  const [projectName, setProjectName] = useState('');
  const [sourceFile, setSourceFile] = useState<File | null>(null);
  const [parsedProject, setParsedProject] = useState<AutoTestProject | null>(null);
  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);
  const [operationSearch, setOperationSearch] = useState('');
  const [clientType, setClientType] = useState<'httpx' | 'requests'>('httpx');
  const [authConfig, setAuthConfig] = useState<AuthEnvironmentConfig>(defaultAuth);
  const [ruleTemplateId, setRuleTemplateId] = useState<number>();
  const [skillIds, setSkillIds] = useState<number[]>([]);
  const [supplement, setSupplement] = useState('');
  const [rules, setRules] = useState<{ id: number; name: string; description?: string }[]>([]);
  const [skills, setSkills] = useState<{ id: number; name: string; description?: string; category: string }[]>([]);
  const [generationLimits, setGenerationLimits] = useState<GenerationLimits | null>(null);
  const [generationOptionsLoaded, setGenerationOptionsLoaded] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [detailOpen, setDetailOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailProject, setDetailProject] = useState<AutoTestProject | null>(null);
  const [versions, setVersions] = useState<GenerationVersion[]>([]);
  const [currentVersion, setCurrentVersion] = useState<GenerationVersion | null>(null);
  const [preview, setPreview] = useState<{ path: string; language: string; content: string } | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [regenerateKeys, setRegenerateKeys] = useState<string[]>([]);
  const [regenerateNote, setRegenerateNote] = useState('');

  const createDirty = view === 'create' && Boolean(
    projectName.trim() || sourceFile || parsedProject || step > 0 || skillIds.length || supplement.trim()
    || clientType !== 'httpx' || authConfig.type !== 'none'
    || (ruleTemplateId && rules.length && ruleTemplateId !== rules[0].id)
  );
  const regenerateDirty = detailOpen && Boolean(regenerateKeys.length || regenerateNote.trim());
  useUnsavedChanges(createDirty || regenerateDirty);

  const fetchProjects = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const data = await listProjects({ limit: 100 });
      setProjects(data.items || []);
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => { fetchProjects(); }, [fetchProjects]);

  useEffect(() => {
    if (!projects.some((item) => ['pending', 'generating'].includes(item.latest_status || ''))) return;
    const timer = window.setInterval(() => fetchProjects(true), 3000);
    return () => window.clearInterval(timer);
  }, [projects, fetchProjects]);

  useEffect(() => {
    if (view !== 'create' || generationOptionsLoaded) return;
    getGenerationOptions().then((data) => {
      const nextRules = data.rules || [];
      setRules(nextRules);
      setSkills(data.skills || []);
      setGenerationLimits(data.limits);
      setGenerationOptionsLoaded(true);
      if (!ruleTemplateId && nextRules.length) setRuleTemplateId(nextRules[0].id);
    });
  }, [view, generationOptionsLoaded, ruleTemplateId]);

  const resetCreate = () => {
    setStep(0);
    setProjectName('');
    setSourceFile(null);
    setParsedProject(null);
    setSelectedKeys([]);
    setOperationSearch('');
    setClientType('httpx');
    setAuthConfig(defaultAuth);
    setRuleTemplateId(undefined);
    setSkillIds([]);
    setSupplement('');
  };

  const beginCreate = () => {
    resetCreate();
    setGenerationOptionsLoaded(false);
    setGenerationLimits(null);
    setView('create');
  };

  const parseDocument = async () => {
    if (!projectName.trim() || !sourceFile) {
      message.warning('请填写项目名称并选择接口文档');
      return;
    }
    setSubmitting(true);
    try {
      const project = await uploadProject(sourceFile, projectName.trim());
      setParsedProject(project);
      setSelectedKeys(project.operations.map((item) => item.operation_key));
      setStep(1);
      message.success(`已解析 ${project.operation_count} 个接口`);
    } finally {
      setSubmitting(false);
    }
  };

  const filteredOperations = useMemo(() => {
    const operations = parsedProject?.operations || [];
    const query = operationSearch.trim().toLowerCase();
    if (!query) return operations;
    return operations.filter((item) => `${item.name} ${item.method} ${item.path} ${item.group}`.toLowerCase().includes(query));
  }, [parsedProject, operationSearch]);

  const groupedOperations = useMemo(() => {
    const groups = new Map<string, NormalizedOperation[]>();
    filteredOperations.forEach((operation) => groups.set(operation.group, [...(groups.get(operation.group) || []), operation]));
    return [...groups.entries()];
  }, [filteredOperations]);

  const authValid = useMemo(() => {
    if (authConfig.type === 'none') return true;
    if (authConfig.type === 'bearer') return Boolean(authConfig.token_env);
    if (authConfig.type === 'basic') return Boolean(authConfig.username_env && authConfig.password_env);
    if (authConfig.type === 'api_key') return Boolean(authConfig.header_name && authConfig.api_key_env);
    return Boolean(authConfig.header_name && authConfig.header_value_env);
  }, [authConfig]);

  const submitGeneration = async () => {
    if (!parsedProject || !ruleTemplateId || !selectedKeys.length || !authValid) {
      message.warning('生成配置不完整');
      return;
    }
    setSubmitting(true);
    try {
      const payload: GenerationPayload = {
        selected_operation_keys: selectedKeys,
        client_type: clientType,
        auth_config: authConfig,
        rule_template_id: ruleTemplateId,
        skill_ids: skillIds,
        supplement: supplement.trim() || undefined,
      };
      await createVersion(parsedProject.id, payload);
      message.success('生成任务已提交');
      setView('list');
      resetCreate();
      fetchProjects();
    } finally {
      setSubmitting(false);
    }
  };

  const loadDetail = useCallback(async (projectId: number, preferredVersionId?: number) => {
    setDetailLoading(true);
    try {
      const [project, versionData] = await Promise.all([getProject(projectId), listVersions(projectId)]);
      setDetailProject(project);
      setVersions(versionData.items || []);
      const selected = (versionData.items || []).find((item) => item.id === preferredVersionId)
        || (versionData.items || []).find((item) => item.id === project.latest_version_id)
        || versionData.items?.[0]
        || null;
      setCurrentVersion(selected);
      setPreview(null);
      setRegenerateKeys([]);
      setRegenerateNote('');
    } finally {
      setDetailLoading(false);
    }
  }, []);

  const openDetail = async (project: AutoTestProject) => {
    setDetailOpen(true);
    await loadDetail(project.id);
  };

  useEffect(() => {
    if (!detailOpen || !detailProject || !currentVersion || !['pending', 'generating'].includes(currentVersion.status)) return;
    const timer = window.setInterval(async () => {
      const next = await getVersion(detailProject.id, currentVersion.id);
      setCurrentVersion(next);
      if (!['pending', 'generating'].includes(next.status)) {
        const versionData = await listVersions(detailProject.id);
        setVersions(versionData.items || []);
        fetchProjects(true);
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [detailOpen, detailProject, currentVersion, fetchProjects]);

  const selectVersion = (versionId: number) => {
    const version = versions.find((item) => item.id === versionId) || null;
    setCurrentVersion(version);
    setPreview(null);
    setRegenerateKeys([]);
    setRegenerateNote('');
  };

  const returnToList = async () => {
    if (createDirty && !(await confirmDiscardChanges('当前脚本生成配置将被清空。'))) return;
    setView('list');
    resetCreate();
  };

  const closeDetail = async () => {
    if (regenerateDirty && !(await confirmDiscardChanges('当前定向重生成配置将被清空。'))) return;
    setDetailOpen(false);
    setRegenerateKeys([]);
    setRegenerateNote('');
  };

  const selectFile = async (keys: React.Key[]) => {
    if (!detailProject || !currentVersion || !keys.length || String(keys[0]).startsWith('folder:')) return;
    setPreviewLoading(true);
    try {
      setPreview(await previewVersionFile(detailProject.id, currentVersion.id, String(keys[0])));
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleDownload = async (project: AutoTestProject, version: GenerationVersion) => {
    const blob = await downloadVersion(project.id, version.id);
    saveBlob(blob, `${project.name}-v${version.version_number}.zip`);
  };

  const handleRegenerate = async () => {
    if (!detailProject || !currentVersion || !regenerateKeys.length) return;
    setSubmitting(true);
    try {
      const next = await regenerateVersion(detailProject.id, currentVersion.id, {
        selected_operation_keys: regenerateKeys,
        supplement: regenerateNote.trim() || undefined,
      });
      message.success(`版本 v${next.version_number} 已提交`);
      await loadDetail(detailProject.id, next.id);
      fetchProjects(true);
    } finally {
      setSubmitting(false);
    }
  };

  const columns = [
    { title: '项目名称', dataIndex: 'name', ellipsis: true, render: (value: string, record: AutoTestProject) => <Button type="link" className="project-link" onClick={() => openDetail(record)}>{value}</Button> },
    { title: '文档类型', dataIndex: 'document_type', width: 120, render: (value: string) => <Tag>{value === 'openapi' ? 'OpenAPI' : 'Postman 2.1'}</Tag> },
    { title: '接口数', dataIndex: 'operation_count', width: 90 },
    { title: '最新版本', width: 100, render: (_: unknown, record: AutoTestProject) => record.latest_version_number ? `v${record.latest_version_number}` : '-' },
    { title: '生成状态', width: 150, render: (_: unknown, record: AutoTestProject) => statusTag(record.latest_status) },
    { title: '静态校验', width: 110, render: (_: unknown, record: AutoTestProject) => record.latest_validation_status === 'passed' ? <Tag icon={<CheckCircleOutlined />} color="success">通过</Tag> : record.latest_validation_status === 'failed' ? <Tag icon={<WarningOutlined />} color="error">未通过</Tag> : '-' },
    { title: '创建时间', dataIndex: 'created_at', width: 170, render: (value: string) => dayjs(value).format('YYYY-MM-DD HH:mm:ss') },
    {
      title: '操作', width: 180, fixed: 'right' as const,
      render: (_: unknown, record: AutoTestProject) => (
        <Space>
          <Button size="small" icon={<CodeOutlined />} onClick={() => openDetail(record)}>查看</Button>
          {hasPermission('auto_test:delete') && (
            <Popconfirm title="删除脚本项目" description="源文档、版本记录和所有产物都会删除。" onConfirm={async () => { await deleteProject(record.id); message.success('项目已删除'); fetchProjects(); }}>
              <Button size="small" danger icon={<DeleteOutlined />} aria-label="删除项目" />
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ];

  if (view === 'create') {
    return (
      <div className="auto-test-page">
        <PageHeader title="新建接口测试脚本" extra={<Button icon={<ArrowLeftOutlined />} onClick={returnToList}>返回项目列表</Button>} />
        <div className="wizard-shell">
          <Steps current={step} responsive items={[{ title: '上传文档' }, { title: '确认接口' }, { title: '配置生成' }, { title: '确认成本' }]} />
          <div className="wizard-content">
            {step === 0 && (
              <div className="upload-step">
                <Title level={4}>上传接口文档</Title>
                <Form layout="vertical">
                  <Form.Item label="项目名称" required><Input value={projectName} onChange={(event) => setProjectName(event.target.value)} maxLength={255} placeholder="例如：订单服务接口测试" /></Form.Item>
                  <Form.Item label="接口文档" required extra={`支持 OpenAPI 3.0/3.1 JSON/YAML、Postman Collection 2.1 JSON，最大 ${formatBytes(generationLimits?.max_spec_size)}。`}>
                    <Dragger maxCount={1} accept=".json,.yaml,.yml" beforeUpload={(file) => { setSourceFile(file); return false; }} onRemove={() => { setSourceFile(null); return true; }}>
                      <p className="ant-upload-drag-icon"><UploadOutlined /></p>
                      <p className="ant-upload-text">拖拽文件到此处，或点击选择文件</p>
                    </Dragger>
                  </Form.Item>
                </Form>
                <div className="wizard-actions"><Button type="primary" loading={submitting} onClick={parseDocument}>解析文档</Button></div>
              </div>
            )}

            {step === 1 && parsedProject && (
              <div>
                <div className="step-heading"><div><Title level={4}>确认接口</Title><Text type="secondary">已识别 {parsedProject.operation_count} 个接口，按文档分组展示。</Text></div><Input allowClear prefix={<SearchOutlined />} value={operationSearch} onChange={(event) => setOperationSearch(event.target.value)} placeholder="搜索接口名称、方法或路径" className="operation-search" /></div>
                {parsedProject.parse_warnings.length > 0 && <Alert className="section-alert" type="warning" showIcon message={`解析完成，发现 ${parsedProject.parse_warnings.length} 条警告`} description={parsedProject.parse_warnings.map((warning, index) => <div key={`${warning.code}-${index}`}>{warning.message}{warning.item ? `：${warning.item}` : ''}</div>)} />}
                <Descriptions size="small" bordered column={{ xs: 1, sm: 2, md: 3 }} items={[
                  { key: 'type', label: '文档类型', children: parsedProject.document_type === 'openapi' ? 'OpenAPI 3.x' : 'Postman 2.1' },
                  { key: 'auth', label: '鉴权识别', children: parsedProject.auth_schemes.length ? parsedProject.auth_schemes.map((item) => String(item.name || item.type)).join(', ') : '未识别' },
                  { key: 'selected', label: '已选择', children: `${selectedKeys.length} / ${parsedProject.operation_count}` },
                ]} />
                <Collapse className="operation-groups" defaultActiveKey={groupedOperations.slice(0, 2).map(([group]) => group)} items={groupedOperations.map(([group, operations]) => {
                  const keys = operations.map((item) => item.operation_key);
                  const checkedCount = keys.filter((key) => selectedKeys.includes(key)).length;
                  return {
                    key: group,
                    label: <div className="group-label"><Checkbox checked={checkedCount === keys.length} indeterminate={checkedCount > 0 && checkedCount < keys.length} onClick={(event) => event.stopPropagation()} onChange={(event) => setSelectedKeys(event.target.checked ? [...new Set([...selectedKeys, ...keys])] : selectedKeys.filter((key) => !keys.includes(key)))} /> <span>{group}</span><Text type="secondary">{checkedCount}/{keys.length}</Text></div>,
                    children: <div className="operation-list">{operations.map((operation) => <label className="operation-row" key={operation.operation_key}><Checkbox checked={selectedKeys.includes(operation.operation_key)} onChange={(event) => setSelectedKeys(event.target.checked ? [...selectedKeys, operation.operation_key] : selectedKeys.filter((key) => key !== operation.operation_key))} /><Tag color={methodColors[operation.method]} className="method-tag">{operation.method}</Tag><span className="operation-name">{operation.name}</span><code>{operation.path}</code></label>)}</div>,
                  };
                })} />
                <div className="wizard-actions"><Button onClick={() => setStep(0)}>上一步</Button><Button type="primary" disabled={!selectedKeys.length} onClick={() => setStep(2)}>配置生成</Button></div>
              </div>
            )}

            {step === 2 && (
              <div>
                <Title level={4}>配置生成</Title>
                <Alert className="section-alert" type="info" showIcon message="数据发送提示" description="接口文档、所选规则、技能和补充说明会发送给已配置的模型。请勿填写密钥、真实凭据或生产敏感数据。" />
                <Form layout="vertical" className="generation-form">
                  <Form.Item label="HTTP 客户端" required><Segmented block value={clientType} onChange={(value) => setClientType(value as 'httpx' | 'requests')} options={[{ label: 'pytest + httpx', value: 'httpx' }, { label: 'pytest + requests', value: 'requests' }]} /></Form.Item>
                  <Form.Item label="接口自动化规则" required><Select value={ruleTemplateId} onChange={setRuleTemplateId} options={rules.map((item) => ({ value: item.id, label: item.name }))} placeholder={rules.length ? '选择一个规则' : '暂无适用规则'} /></Form.Item>
                  <Form.Item label="接口测试技能"><Select mode="multiple" value={skillIds} onChange={setSkillIds} options={skills.map((item) => ({ value: item.id, label: item.name }))} placeholder="可选择多个技能" /></Form.Item>
                  <Form.Item label="鉴权环境变量映射" required><AuthFields value={authConfig} onChange={setAuthConfig} /></Form.Item>
                  <Form.Item label="补充说明"><Input.TextArea rows={4} maxLength={5000} showCount value={supplement} onChange={(event) => setSupplement(event.target.value)} placeholder="例如：重点覆盖幂等、分页边界和 401/403 场景。不要填写真实 Token。" /></Form.Item>
                </Form>
                <div className="wizard-actions"><Button onClick={() => setStep(1)}>上一步</Button><Button type="primary" disabled={!ruleTemplateId || !authValid} onClick={() => setStep(3)}>确认成本</Button></div>
              </div>
            )}

            {step === 3 && parsedProject && (
              <div>
                <Title level={4}>确认生成范围</Title>
                <div className="cost-summary">
                  <div><Text type="secondary">接口数量</Text><strong>{selectedKeys.length}</strong></div>
                  <div><Text type="secondary">预计模型批次</Text><strong>{generationLimits ? Math.ceil(selectedKeys.length / generationLimits.ai_batch_size) : '-'}</strong></div>
                  <div><Text type="secondary">HTTP 客户端</Text><strong>{clientType}</strong></div>
                  <div><Text type="secondary">配置上限</Text><strong>{generationLimits ? `${generationLimits.max_operations} 个接口` : '-'}</strong><Text type="secondary">{generationLimits ? `最近保留 ${generationLimits.max_versions} 个版本` : '正在读取服务端配置'}</Text></div>
                </div>
                <Alert type="warning" showIcon message="平台不会执行生成代码" description="任务只生成、静态检查和打包 Python 项目。真实执行结果由你在本地或 CI 中运行后获得。" />
                <Descriptions className="confirm-details" bordered size="small" column={1} items={[
                  { key: 'project', label: '项目', children: parsedProject.name },
                  { key: 'rule', label: '规则', children: rules.find((item) => item.id === ruleTemplateId)?.name || '-' },
                  { key: 'skills', label: '技能', children: skillIds.length ? skills.filter((item) => skillIds.includes(item.id)).map((item) => item.name).join('、') : '未选择' },
                  { key: 'auth', label: '鉴权', children: authConfig.type },
                ]} />
                <div className="wizard-actions"><Button onClick={() => setStep(2)}>上一步</Button><Button type="primary" icon={<CodeOutlined />} loading={submitting} onClick={submitGeneration}>提交生成</Button></div>
              </div>
            )}
          </div>
        </div>
      </div>
    );
  }

  const manifestFiles = currentVersion?.generation_manifest?.files || [];
  const versionOperations = (detailProject?.operations || []).filter((item) => currentVersion?.selected_operation_keys.includes(item.operation_key));
  const canRegenerate = currentVersion && ['completed', 'generated_with_warnings'].includes(currentVersion.status);

  return (
    <div className="auto-test-page auto-test-list-page">
      <PageHeader title="接口测试脚本" subtitle="解析接口文档，生成经过静态校验的 pytest 项目" />
      <PageToolbar
        meta={`共 ${projects.length} 个脚本项目`}
        actions={<Space size={8}><Button icon={<ReloadOutlined />} loading={loading} onClick={() => fetchProjects()}>刷新</Button>{hasPermission('auto_test:create') && <Button type="primary" icon={<FileAddOutlined />} onClick={beginCreate}>新建脚本项目</Button>}</Space>}
      />
      <Alert className="list-notice" type="info" showIcon message="平台只生成代码，不执行用户脚本" description="导出后在本地或 CI 中配置 .env 并运行 pytest。平台不接收或保存真实凭据。" />
      <ContentPanel flush>
        <DataTable
          rowKey="id"
          columns={columns}
          dataSource={projects}
          loading={loading}
          scroll={{ x: 1120 }}
          pagination={{ pageSize: 10 }}
          emptyTitle="尚未创建接口测试脚本项目"
          emptyDescription="上传 OpenAPI 或 Postman 文档后，可生成可下载的 pytest 项目。"
          emptyAction={hasPermission('auto_test:create') ? <Button type="primary" onClick={beginCreate}>创建第一个项目</Button> : undefined}
        />
      </ContentPanel>

      <Drawer className="project-drawer" title={detailProject?.name || '脚本项目详情'} width="min(1240px, 96vw)" open={detailOpen} onClose={closeDetail} extra={detailProject && currentVersion && hasPermission('auto_test:export') && ['completed', 'generated_with_warnings'].includes(currentVersion.status) ? <Button type="primary" icon={<DownloadOutlined />} onClick={() => handleDownload(detailProject, currentVersion)}>下载 ZIP</Button> : null}>
        {detailLoading ? <Skeleton active paragraph={{ rows: 10 }} /> : !detailProject ? <Empty /> : versions.length === 0 ? <Result icon={<CodeOutlined />} title="文档已解析，尚未生成版本" subTitle="返回项目列表后重新进入创建流程配置生成。" /> : currentVersion && (
          <div className="detail-layout">
            <div className="version-toolbar"><Space wrap><Text strong>版本</Text><Select value={currentVersion.id} onChange={selectVersion} options={versions.map((item) => ({ value: item.id, label: `v${item.version_number} · ${statusMap[item.status]?.text || item.status}` }))} />{statusTag(currentVersion.status)}<Tag>{currentVersion.client_type}</Tag></Space><Text type="secondary">{dayjs(currentVersion.created_at).format('YYYY-MM-DD HH:mm:ss')}</Text></div>
            {['pending', 'generating'].includes(currentVersion.status) && <div className="generating-state"><Progress percent={currentVersion.status === 'pending' ? 15 : 65} status="active" showInfo={false} /><Text>后台正在生成和静态校验项目...</Text></div>}
            {currentVersion.error_message && <Alert type="error" showIcon message="生成失败" description={currentVersion.error_message} />}
            {currentVersion.validation_results && (
              <div className="validation-band">
                <div><Text type="secondary">接口覆盖</Text><strong>{currentVersion.validation_results.summary.covered_operations}/{currentVersion.validation_results.summary.operations}</strong></div>
                <div><Text type="secondary">测试函数</Text><strong>{currentVersion.test_count}</strong></div>
                <div><Text type="secondary">Python 文件</Text><strong>{currentVersion.validation_results.summary.python_files}</strong></div>
                <div><Text type="secondary">静态校验</Text><strong className={currentVersion.validation_results.status === 'passed' ? 'success-text' : 'error-text'}>{currentVersion.validation_results.status === 'passed' ? '通过' : '未通过'}</strong></div>
              </div>
            )}
            {(currentVersion.validation_results?.issues.length || currentVersion.generation_manifest?.warnings.length) ? <Collapse className="issue-collapse" items={[{ key: 'issues', label: `校验与生成问题 (${(currentVersion.validation_results?.issues.length || 0) + (currentVersion.generation_manifest?.warnings.length || 0)})`, children: <div className="issue-list">{currentVersion.validation_results?.issues.map((issue, index) => <Alert key={`validation-${index}`} type={issue.severity === 'error' ? 'error' : 'warning'} showIcon message={`${issue.code}${issue.file ? ` · ${issue.file}${issue.line ? `:${issue.line}` : ''}` : ''}`} description={issue.message} />)}{currentVersion.generation_manifest?.warnings.map((warning, index) => <Alert key={`warning-${index}`} type="warning" showIcon message={warning.code} description={warning.message} />)}</div> }] } /> : null}
            {(currentVersion.generation_manifest?.ai_skipped_operation_keys?.length || currentVersion.generation_manifest?.deduplication?.removed_scenarios) ? <Alert className="section-alert" type="info" showIcon message="AI 场景优化" description={`基础用例已覆盖并跳过 AI：${currentVersion.generation_manifest?.ai_skipped_operation_keys?.length || 0} 个接口；移除可执行行为重复场景：${currentVersion.generation_manifest?.deduplication?.removed_scenarios || 0} 个。`} /> : null}
            {currentVersion.generation_manifest?.ai_diagnostics?.length ? <Collapse className="issue-collapse" items={[{ key: 'ai-diagnostics', label: `AI 生成诊断 (${currentVersion.generation_manifest.ai_diagnostics.length})`, children: <div className="issue-list">{currentVersion.generation_manifest.ai_diagnostics.map((diagnostic) => { const repaired = diagnostic.success_mode === 'raw_json_repair'; const failed = !diagnostic.success_mode; return <Alert key={`ai-diagnostic-${diagnostic.batch}`} type={failed ? 'warning' : repaired ? 'info' : 'success'} showIcon message={`第 ${diagnostic.batch} 批：${repaired ? '兼容模式修复成功' : failed ? '已降级为基础用例' : '结构化生成成功'}`} description={diagnostic.attempts.map((attempt) => `${attempt.mode} · ${attempt.latency_ms}ms · ${attempt.result === 'success' ? '成功' : `${attempt.error_category}: ${attempt.error_summary}`}`).join('；')} />; })}</div> }] } /> : null}
            {manifestFiles.length > 0 && (
              <div className="workspace-preview">
                <aside className="file-tree-panel"><div className="panel-title">项目文件</div><Tree showIcon blockNode defaultExpandAll treeData={buildFileTree(manifestFiles)} onSelect={selectFile} /></aside>
                <section className="code-preview-panel"><div className="code-toolbar"><span>{preview?.path || '选择文件预览'}</span>{preview && <Tag>{preview.language}</Tag>}</div>{previewLoading ? <Skeleton active paragraph={{ rows: 12 }} /> : preview ? <pre className="code-view" aria-label={`${preview.path} 只读代码预览`}>{preview.content.split('\n').map(highlightedLine)}</pre> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="从左侧文件树选择文件" />}</section>
              </div>
            )}
            {canRegenerate && hasPermission('auto_test:generate') && (
              <Collapse className="regenerate-panel" items={[{ key: 'regenerate', label: '定向重生成', children: <div><Text type="secondary">选择需要调整的接口。新版本会保留其余接口现有场景，并重新生成完整项目。</Text><Checkbox.Group className="regenerate-list" value={regenerateKeys} onChange={(values) => setRegenerateKeys(values as string[])}>{versionOperations.map((operation) => <Checkbox value={operation.operation_key} key={operation.operation_key}><Tag color={methodColors[operation.method]}>{operation.method}</Tag>{operation.name}<code>{operation.path}</code></Checkbox>)}</Checkbox.Group><Input.TextArea rows={3} value={regenerateNote} onChange={(event) => setRegenerateNote(event.target.value)} maxLength={5000} showCount placeholder="补充这次重生成的调整要求，请勿填写密钥或生产数据。" /><div className="regenerate-action"><Button type="primary" icon={<ReloadOutlined />} disabled={!regenerateKeys.length} loading={submitting} onClick={handleRegenerate}>创建新版本</Button></div></div> }] } />
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}
