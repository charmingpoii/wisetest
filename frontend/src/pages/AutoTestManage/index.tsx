import { useCallback, useEffect, useMemo, useState } from 'react';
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
  InputNumber,
  Modal,
  Popconfirm,
  Progress,
  Radio,
  Result,
  Segmented,
  Select,
  Skeleton,
  Space,
  Steps,
  Switch,
  Table,
  Tabs,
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
  PlusOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  RobotOutlined,
  SaveOutlined,
  SearchOutlined,
  UploadOutlined,
  WarningOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import Editor from '@monaco-editor/react';
import '@/lib/monaco';

import {
  type AuthEnvironmentConfig,
  type AutoTestProject,
  type AutoTestExecution,
  type AutoTestSchedule,
  type AIChangeProposal,
  type GenerationPayload,
  type GenerationLimits,
  type GenerationVersion,
  type ManifestFile,
  type NormalizedOperation,
  applyScriptChangeset,
  archiveAutoTestSchedule,
  createAutoTestSchedule,
  createVersion,
  deleteProject,
  downloadVersion,
  executeVersion,
  getExecution,
  getProject,
  getGenerationOptions,
  listAutoTestSchedules,
  getVersion,
  importPytestProject,
  listProjects,
  listVersions,
  previewVersionFile,
  proposeAIChanges,
  regenerateVersion,
  runAutoTestSchedule,
  updateAutoTestSchedule,
  uploadProject,
  importPostmanProject,
} from '@/api/autoTest';
import { listUIEnvironments, type UIEnvironmentProfile } from '@/api/uiTest';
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

type WorkspaceTab = 'scenarios' | 'assets' | 'schedules';
type ScenarioRow = NormalizedOperation & { project_id: number; project_name: string };

interface ScheduleFormValues {
  name: string;
  project_id: number;
  version_id: number;
  environment_profile_id: number;
  interval_minutes: number;
  timezone: string;
  timeout_seconds: number;
  enabled: boolean;
}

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
  const { hasPermission, user } = useAuthStore();
  const [projects, setProjects] = useState<AutoTestProject[]>([]);
  const [loading, setLoading] = useState(false);
  const [workspaceTab, setWorkspaceTab] = useState<WorkspaceTab>('assets');
  const [scenarioRows, setScenarioRows] = useState<ScenarioRow[]>([]);
  const [scenarioLoading, setScenarioLoading] = useState(false);
  const [schedules, setSchedules] = useState<AutoTestSchedule[]>([]);
  const [scheduleLoading, setScheduleLoading] = useState(false);
  const [scheduleOpen, setScheduleOpen] = useState(false);
  const [scheduleSaving, setScheduleSaving] = useState(false);
  const [editingSchedule, setEditingSchedule] = useState<AutoTestSchedule | null>(null);
  const [scheduleVersions, setScheduleVersions] = useState<GenerationVersion[]>([]);
  const [scheduleForm] = Form.useForm<ScheduleFormValues>();
  const [view, setView] = useState<'list' | 'create'>('list');
  const [step, setStep] = useState(0);
  const [projectName, setProjectName] = useState('');
  const [sourceFile, setSourceFile] = useState<File | null>(null);
  const [postmanUid, setPostmanUid] = useState('');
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
  const [scriptImportOpen, setScriptImportOpen] = useState(false);
  const [scriptImportName, setScriptImportName] = useState('');
  const [scriptImportFile, setScriptImportFile] = useState<File | null>(null);
  const [scriptImporting, setScriptImporting] = useState(false);

  const [detailOpen, setDetailOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailProject, setDetailProject] = useState<AutoTestProject | null>(null);
  const [versions, setVersions] = useState<GenerationVersion[]>([]);
  const [currentVersion, setCurrentVersion] = useState<GenerationVersion | null>(null);
  const [preview, setPreview] = useState<{ path: string; language: string; content: string } | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewOriginal, setPreviewOriginal] = useState('');
  const [previewSaving, setPreviewSaving] = useState(false);
  const [executionOpen, setExecutionOpen] = useState(false);
  const [executionSubmitting, setExecutionSubmitting] = useState(false);
  const [executionEnvironmentId, setExecutionEnvironmentId] = useState<number>();
  const [executionTimeout, setExecutionTimeout] = useState(300);
  const [executionEnvironments, setExecutionEnvironments] = useState<UIEnvironmentProfile[]>([]);
  const [execution, setExecution] = useState<AutoTestExecution | null>(null);
  const [aiChangePrompt, setAIChangePrompt] = useState('');
  const [aiChangeProposal, setAIChangeProposal] = useState<AIChangeProposal | null>(null);
  const [aiChanging, setAIChanging] = useState(false);
  const [regenerateKeys, setRegenerateKeys] = useState<string[]>([]);
  const [regenerateNote, setRegenerateNote] = useState('');

  const createDirty = view === 'create' && Boolean(
    projectName.trim() || sourceFile || postmanUid.trim() || parsedProject || step > 0 || skillIds.length || supplement.trim()
    || clientType !== 'httpx' || authConfig.type !== 'none'
    || (ruleTemplateId && rules.length && ruleTemplateId !== rules[0].id)
  );
  const previewDirty = Boolean(preview && preview.content !== previewOriginal);
  const regenerateDirty = detailOpen && Boolean(regenerateKeys.length || regenerateNote.trim());
  useUnsavedChanges(createDirty || regenerateDirty || previewDirty);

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

  const fetchSchedules = useCallback(async () => {
    setScheduleLoading(true);
    try {
      const data = await listAutoTestSchedules();
      setSchedules(data.items || []);
    } finally {
      setScheduleLoading(false);
    }
  }, []);

  useEffect(() => {
    if (workspaceTab !== 'scenarios') return;
    setScenarioLoading(true);
    Promise.all(projects.map((project) => getProject(project.id)))
      .then((details) => setScenarioRows(details.flatMap((project) => project.operations.map((operation) => ({
        ...operation,
        project_id: project.id,
        project_name: project.name,
      })))))
      .finally(() => setScenarioLoading(false));
  }, [workspaceTab, projects]);

  useEffect(() => {
    if (workspaceTab === 'schedules') void fetchSchedules();
  }, [workspaceTab, fetchSchedules]);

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
    setPostmanUid('');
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

  const parseDocument = async (fromPostman = false) => {
    const name = projectName.trim();
    const uid = postmanUid.trim();
    if (!name || (fromPostman ? !uid : !sourceFile)) {
      message.warning(fromPostman ? '请填写项目名称和 Collection UID' : '请填写项目名称并选择接口文档');
      return;
    }
    setSubmitting(true);
    try {
      const project = fromPostman ? await importPostmanProject(uid, name) : await uploadProject(sourceFile!, name);
      setParsedProject(project);
      setSelectedKeys(project.operations.map((item) => item.operation_key));
      setStep(1);
      message.success(`已解析 ${project.operation_count} 个接口`);
    } catch {
      // The request client shows the server's error.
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
      setPreviewOriginal('');
      setRegenerateKeys([]);
      setRegenerateNote('');
      setAIChangePrompt('');
      setAIChangeProposal(null);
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

  useEffect(() => {
    if (!detailProject || !execution || !['queued', 'running'].includes(execution.status)) return;
    const timer = window.setInterval(async () => {
      const next = await getExecution(detailProject.id, execution.id);
      setExecution(next);
      if (!['queued', 'running'].includes(next.status)) window.clearInterval(timer);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [detailProject, execution]);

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
      const file = await previewVersionFile(detailProject.id, currentVersion.id, String(keys[0]));
      setPreview(file);
      setPreviewOriginal(file.content);
    } finally {
      setPreviewLoading(false);
    }
  };

  const savePreview = async () => {
    const hash = currentVersion?.generation_manifest?.source_hash;
    if (!detailProject || !currentVersion || !preview || !hash || !previewDirty) return;
    setPreviewSaving(true);
    try {
      const next = await applyScriptChangeset(detailProject.id, currentVersion.id, {
        expected_source_hash: hash,
        description: `在线修改 ${preview.path}`,
        changes: [{ path: preview.path, content: preview.content }],
      });
      message.success(`已保存为 v${next.version_number}，原版本保持不变`);
      await loadDetail(detailProject.id, next.id);
      await fetchProjects(true);
    } finally {
      setPreviewSaving(false);
    }
  };

  const submitScriptImport = async () => {
    if (!scriptImportName.trim() || !scriptImportFile) {
      message.warning('请填写项目名称并选择 pytest 脚本或 ZIP');
      return;
    }
    setScriptImporting(true);
    try {
      const project = await importPytestProject(scriptImportFile, scriptImportName.trim());
      message.success('pytest 脚本项目已导入');
      setScriptImportOpen(false);
      setScriptImportName('');
      setScriptImportFile(null);
      await fetchProjects();
      await openDetail(project);
    } finally {
      setScriptImporting(false);
    }
  };

  const openExecution = async () => {
    const data = await listUIEnvironments();
    const items = data.items || [];
    setExecutionEnvironments(items);
    setExecutionEnvironmentId(items[0]?.id);
    setExecutionOpen(true);
  };

  const submitExecution = async () => {
    if (!detailProject || !currentVersion || !executionEnvironmentId) return;
    setExecutionSubmitting(true);
    try {
      const task = await executeVersion(detailProject.id, currentVersion.id, {
        environment_profile_id: executionEnvironmentId,
        timeout_seconds: executionTimeout,
      });
      setExecution(task);
      setExecutionOpen(false);
      message.success('接口自动化任务已进入隔离执行队列');
    } finally {
      setExecutionSubmitting(false);
    }
  };

  const loadScheduleVersions = async (projectId: number, selectedVersionId?: number) => {
    const data = await listVersions(projectId);
    const items = (data.items || []).filter((item) => ['completed', 'generated_with_warnings'].includes(item.status));
    setScheduleVersions(items);
    scheduleForm.setFieldValue('version_id', selectedVersionId && items.some((item) => item.id === selectedVersionId)
      ? selectedVersionId
      : items[0]?.id);
  };

  const openScheduleCreate = async () => {
    const environments = (await listUIEnvironments()).items || [];
    setExecutionEnvironments(environments);
    const project = projects.find((item) => item.latest_version_id) || projects[0];
    setEditingSchedule(null);
    scheduleForm.setFieldsValue({
      name: project ? `${project.name} 定时回归` : '',
      project_id: project?.id,
      version_id: project?.latest_version_id,
      environment_profile_id: environments[0]?.id,
      interval_minutes: 1440,
      timezone: 'Asia/Shanghai',
      timeout_seconds: 300,
      enabled: true,
    });
    if (project) await loadScheduleVersions(project.id, project.latest_version_id);
    setScheduleOpen(true);
  };

  const openScheduleEdit = async (item: AutoTestSchedule) => {
    const environments = (await listUIEnvironments()).items || [];
    setExecutionEnvironments(environments);
    setEditingSchedule(item);
    scheduleForm.setFieldsValue({
      name: item.name,
      project_id: item.project_id,
      version_id: item.version_id,
      environment_profile_id: item.environment_profile_id,
      interval_minutes: Math.max(1, Math.round(item.interval_seconds / 60)),
      timezone: item.timezone,
      timeout_seconds: item.timeout_seconds,
      enabled: item.enabled,
    });
    await loadScheduleVersions(item.project_id, item.version_id);
    setScheduleOpen(true);
  };

  const saveSchedule = async (values: ScheduleFormValues) => {
    setScheduleSaving(true);
    try {
      const payload = {
        version_id: values.version_id,
        environment_profile_id: values.environment_profile_id,
        name: values.name,
        schedule: `@every ${values.interval_minutes * 60}`,
        timezone: values.timezone,
        timeout_seconds: values.timeout_seconds,
        enabled: values.enabled,
      };
      if (editingSchedule) await updateAutoTestSchedule(editingSchedule.id, payload);
      else await createAutoTestSchedule({ project_id: values.project_id, ...payload });
      message.success(editingSchedule ? '定时任务已更新' : '定时任务已创建');
      setScheduleOpen(false);
      setEditingSchedule(null);
      await fetchSchedules();
    } finally {
      setScheduleSaving(false);
    }
  };

  const toggleSchedule = async (item: AutoTestSchedule, enabled: boolean) => {
    await updateAutoTestSchedule(item.id, { enabled });
    message.success(enabled ? '定时任务已启用' : '定时任务已停用');
    await fetchSchedules();
  };

  const runSchedule = async (item: AutoTestSchedule) => {
    const next = await runAutoTestSchedule(item.id);
    message.success(`执行 #${next.id} 已进入队列`);
    await fetchSchedules();
  };

  const removeSchedule = async (item: AutoTestSchedule) => {
    await archiveAutoTestSchedule(item.id);
    message.success('定时任务已归档');
    await fetchSchedules();
  };

  const requestAIChanges = async () => {
    if (!detailProject || !currentVersion || !aiChangePrompt.trim()) return;
    setAIChanging(true);
    try {
      setAIChangeProposal(await proposeAIChanges(detailProject.id, currentVersion.id, aiChangePrompt.trim()));
    } finally {
      setAIChanging(false);
    }
  };

  const applyAIChanges = async () => {
    if (!detailProject || !currentVersion || !aiChangeProposal) return;
    setAIChanging(true);
    try {
      const next = await applyScriptChangeset(detailProject.id, currentVersion.id, {
        expected_source_hash: aiChangeProposal.expected_source_hash,
        description: aiChangePrompt.trim(),
        changes: aiChangeProposal.changes.map(({ path, content }) => ({ path, content })),
      });
      message.success(`AI 变更已应用为 v${next.version_number}`);
      await loadDetail(detailProject.id, next.id);
      await fetchProjects(true);
    } finally {
      setAIChanging(false);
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
    { title: '来源类型', dataIndex: 'document_type', width: 120, render: (value: string) => <Tag>{value === 'openapi' ? 'OpenAPI' : value === 'postman' ? 'Postman 2.1' : 'pytest 项目'}</Tag> },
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

  const scenarioColumns = [
    { title: '场景名称', dataIndex: 'name', ellipsis: true },
    { title: '所属资产', dataIndex: 'project_name', width: 190, render: (value: string, row: ScenarioRow) => <Button type="link" onClick={() => { const project = projects.find((item) => item.id === row.project_id); if (project) void openDetail(project); }}>{value}</Button> },
    { title: '方法', dataIndex: 'method', width: 92, render: (value: string) => <Tag color={methodColors[value]}>{value}</Tag> },
    { title: '接口路径', dataIndex: 'path', ellipsis: true, render: (value: string) => <Text code>{value}</Text> },
    { title: '分组', dataIndex: 'group', width: 150 },
    { title: '鉴权', dataIndex: 'auth', width: 90, render: (value: unknown[]) => value?.length ? <Tag color="blue">已配置</Tag> : <Tag>无</Tag> },
  ];

  const scheduleColumns = [
    { title: '任务名称', dataIndex: 'name', ellipsis: true },
    { title: '资产 / 版本', width: 220, render: (_: unknown, item: AutoTestSchedule) => <Space size={6}><Text>{item.project_name || `#${item.project_id}`}</Text><Text code>v{item.version_number || '-'}</Text></Space> },
    { title: '环境', dataIndex: 'environment_name', width: 150, render: (value?: string) => value || '-' },
    { title: '频率', dataIndex: 'interval_seconds', width: 110, render: (value: number) => value % 3600 === 0 ? `${value / 3600} 小时` : `${Math.round(value / 60)} 分钟` },
    { title: '下次运行', dataIndex: 'next_run_at', width: 170, render: (value?: string) => value ? dayjs(value).format('YYYY-MM-DD HH:mm') : '-' },
    { title: '最近结果', dataIndex: 'last_execution', width: 120, render: (value?: AutoTestExecution) => value ? statusTag(value.status) : '-' },
    { title: '启用', dataIndex: 'enabled', width: 72, render: (value: boolean, item: AutoTestSchedule) => <Switch size="small" checked={value} onChange={(checked) => void toggleSchedule(item, checked)} /> },
    {
      title: '操作', width: 210, fixed: 'right' as const,
      render: (_: unknown, item: AutoTestSchedule) => <Space size={4}>
        <Button type="text" size="small" onClick={() => void openScheduleEdit(item)}>编辑</Button>
        <Button type="text" size="small" icon={<PlayCircleOutlined />} onClick={() => void runSchedule(item)}>立即运行</Button>
        <Popconfirm title="归档定时任务" onConfirm={() => void removeSchedule(item)}><Button danger type="text" size="small" icon={<DeleteOutlined />} aria-label={`归档 ${item.name}`} /></Popconfirm>
      </Space>,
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
                  {user?.is_superuser && (
                    <Form.Item label="或使用 Postman Collection" extra="导入允许列表内的接口定义。请求值、凭据和脚本由项目单独配置。">
                      <Input value={postmanUid} onChange={(event) => setPostmanUid(event.target.value)} maxLength={65} placeholder="所有者 ID-Collection UUID" />
                    </Form.Item>
                  )}
                </Form>
                <div className="wizard-actions">
                  <Button type="primary" loading={submitting} onClick={() => void parseDocument()}>解析文档</Button>
                  {user?.is_superuser && <Button disabled={submitting || !postmanUid.trim()} onClick={() => void parseDocument(true)}>从 Postman 导入</Button>}
                </div>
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
                <Alert type="info" showIcon message="生成后可在受控沙箱执行" description="平台会先完成静态检查和打包；生成成功后，可选择已配置的环境执行 pytest，也可导出到本地或 CI。" />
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
      <PageHeader title="接口自动化" subtitle="从业务场景到可维护脚本、定时回归与隔离执行" />
      <Tabs activeKey={workspaceTab} onChange={(key) => setWorkspaceTab(key as WorkspaceTab)} className="api-workspace-tabs">
        <Tabs.TabPane tab="场景" key="scenarios">
          <PageToolbar meta={`共 ${scenarioRows.length} 个接口场景`} actions={<Button icon={<ReloadOutlined />} loading={scenarioLoading} onClick={() => setWorkspaceTab('scenarios')}>刷新</Button>} />
          <ContentPanel flush>
            <Table rowKey={(row) => `${row.project_id}:${row.operation_key}`} columns={scenarioColumns} dataSource={scenarioRows} loading={scenarioLoading} scroll={{ x: 980 }} pagination={{ pageSize: 12 }} locale={{ emptyText: '暂无接口场景，请先导入 OpenAPI 或 Postman 文档' }} />
          </ContentPanel>
        </Tabs.TabPane>
        <Tabs.TabPane tab="脚本资产" key="assets">
          <PageToolbar
            className="automation-project-toolbar"
            meta={`共 ${projects.length} 个脚本项目`}
            actions={<Space size={[8, 8]} wrap><Button icon={<ReloadOutlined />} loading={loading} onClick={() => fetchProjects()}>刷新</Button>{hasPermission('auto_test:create') && <Button icon={<UploadOutlined />} onClick={() => setScriptImportOpen(true)}>导入 pytest</Button>}{hasPermission('auto_test:create') && <Button type="primary" icon={<FileAddOutlined />} onClick={beginCreate}>AI 生成脚本</Button>}</Space>}
          />
          <Alert className="list-notice" type="info" showIcon message="脚本可在线维护并在隔离沙箱执行" description="环境变量由环境配置安全注入；脚本也可导出到本地或 CI，平台不会把真实凭据写入源码。" />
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
        </Tabs.TabPane>
        <Tabs.TabPane tab="定时任务" key="schedules">
          <PageToolbar meta={`共 ${schedules.length} 个定时任务`} actions={<Space><Button icon={<ReloadOutlined />} loading={scheduleLoading} onClick={() => void fetchSchedules()}>刷新</Button>{hasPermission('auto_test:execute') && <Button type="primary" icon={<PlusOutlined />} onClick={() => void openScheduleCreate()}>新建定时任务</Button>}</Space>} />
          <ContentPanel flush>
            <Table rowKey="id" columns={scheduleColumns} dataSource={schedules} loading={scheduleLoading} scroll={{ x: 1180 }} pagination={{ pageSize: 10 }} locale={{ emptyText: '暂无接口自动化定时任务' }} />
          </ContentPanel>
        </Tabs.TabPane>
      </Tabs>

      <Modal
        title="导入已有 pytest 脚本"
        open={scriptImportOpen}
        onCancel={() => { setScriptImportOpen(false); setScriptImportFile(null); }}
        onOk={() => void submitScriptImport()}
        okText="导入项目"
        confirmLoading={scriptImporting}
      >
        <Form layout="vertical">
          <Form.Item label="项目名称" required>
            <Input value={scriptImportName} onChange={(event) => setScriptImportName(event.target.value)} placeholder="例如：订单接口回归" />
          </Form.Item>
          <Form.Item label="pytest 文件或 ZIP" required>
            <Dragger accept=".py,.zip" maxCount={1} beforeUpload={(file) => { setScriptImportFile(file); return false; }} onRemove={() => { setScriptImportFile(null); return true; }}>
              <p className="ant-upload-drag-icon"><UploadOutlined /></p>
              <p className="ant-upload-text">拖入单个 pytest 文件或完整项目 ZIP</p>
              <p className="ant-upload-hint">ZIP 中的依赖必须精确锁定版本并附 SHA-256 哈希</p>
            </Dragger>
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={editingSchedule ? '编辑接口自动化定时任务' : '新建接口自动化定时任务'}
        open={scheduleOpen}
        onCancel={() => { setScheduleOpen(false); setEditingSchedule(null); scheduleForm.resetFields(); }}
        onOk={() => scheduleForm.submit()}
        okText={editingSchedule ? '保存修改' : '创建任务'}
        confirmLoading={scheduleSaving}
        destroyOnHidden
      >
        <Form form={scheduleForm} layout="vertical" onFinish={(values) => void saveSchedule(values)}>
          <Form.Item name="name" label="任务名称" rules={[{ required: true, message: '请输入任务名称' }, { max: 255 }]}>
            <Input placeholder="例如：订单接口每日回归" />
          </Form.Item>
          <div className="two-column-fields">
            <Form.Item name="project_id" label="脚本资产" rules={[{ required: true, message: '请选择脚本资产' }]}>
              <Select
                disabled={Boolean(editingSchedule)}
                options={projects.map((item) => ({ value: item.id, label: item.name, disabled: !item.latest_version_id }))}
                placeholder="选择已生成脚本的资产"
                onChange={(projectId) => void loadScheduleVersions(projectId)}
              />
            </Form.Item>
            <Form.Item name="version_id" label="固定版本" rules={[{ required: true, message: '请选择版本' }]}>
              <Select options={scheduleVersions.map((item) => ({ value: item.id, label: `v${item.version_number} · ${statusMap[item.status]?.text || item.status}` }))} placeholder="选择执行版本" />
            </Form.Item>
          </div>
          <Form.Item name="environment_profile_id" label="运行环境" rules={[{ required: true, message: '请选择运行环境' }]}>
            <Select options={executionEnvironments.map((item) => ({ value: item.id, label: `${item.name} (r${item.revision})` }))} placeholder={executionEnvironments.length ? '选择隔离执行环境' : '请先在 UI 自动化中创建环境'} />
          </Form.Item>
          <div className="two-column-fields">
            <Form.Item name="interval_minutes" label="运行间隔" rules={[{ required: true, message: '请输入运行间隔' }]}>
              <InputNumber min={5} max={525600} addonAfter="分钟" style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="timezone" label="时区" rules={[{ required: true, message: '请输入时区' }]}>
              <Input placeholder="Asia/Shanghai" />
            </Form.Item>
          </div>
          <div className="two-column-fields schedule-final-row">
            <Form.Item name="timeout_seconds" label="单次超时" rules={[{ required: true, message: '请输入超时时间' }]}>
              <InputNumber min={10} max={1800} addonAfter="秒" style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="enabled" label="任务状态" valuePropName="checked">
              <Switch checkedChildren="启用" unCheckedChildren="停用" />
            </Form.Item>
          </div>
        </Form>
      </Modal>

      <Modal
        title="运行接口自动化脚本"
        open={executionOpen}
        onCancel={() => setExecutionOpen(false)}
        onOk={() => void submitExecution()}
        okText="提交运行"
        confirmLoading={executionSubmitting}
        okButtonProps={{ disabled: !executionEnvironmentId }}
      >
        <Form layout="vertical">
          <Form.Item label="运行环境" required>
            <Select value={executionEnvironmentId} onChange={setExecutionEnvironmentId} options={executionEnvironments.map((item) => ({ value: item.id, label: `${item.name} (r${item.revision})` }))} placeholder={executionEnvironments.length ? '选择环境' : '请先在 UI 自动化中创建环境'} />
          </Form.Item>
          <Form.Item label="超时时间">
            <InputNumber min={10} max={1800} value={executionTimeout} onChange={(value) => setExecutionTimeout(value || 300)} addonAfter="秒" style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>

      <Drawer className="project-drawer automation-workbench-drawer" title={detailProject?.name || '脚本项目详情'} width="calc(100vw - 64px)" open={detailOpen} onClose={closeDetail} styles={{ body: { padding: 0 } }} extra={detailProject && currentVersion && hasPermission('auto_test:export') && ['completed', 'generated_with_warnings'].includes(currentVersion.status) ? <Button icon={<DownloadOutlined />} onClick={() => handleDownload(detailProject, currentVersion)}>下载 ZIP</Button> : null}>
        {detailLoading ? <Skeleton active paragraph={{ rows: 10 }} /> : !detailProject ? <Empty /> : versions.length === 0 ? <Result icon={<CodeOutlined />} title="文档已解析，尚未生成版本" subTitle="返回项目列表后重新进入创建流程配置生成。" /> : currentVersion && (
          <div className="detail-layout automation-workbench">
            <div className="version-toolbar workbench-toolbar"><Space wrap><Text strong>{detailProject.name}</Text>{statusTag(currentVersion.status)}<Tag>{currentVersion.client_type}</Tag><Text type="secondary">更新于 {dayjs(currentVersion.created_at).format('YYYY-MM-DD HH:mm')}</Text></Space><Space wrap>{previewDirty && <Tag color="warning">有未保存修改</Tag>}{hasPermission('auto_test:execute') && ['completed', 'generated_with_warnings'].includes(currentVersion.status) && <Button type="primary" icon={<PlayCircleOutlined />} onClick={() => void openExecution()}>运行脚本</Button>}</Space></div>
            {['pending', 'generating'].includes(currentVersion.status) && <div className="generating-state"><Progress percent={currentVersion.status === 'pending' ? 15 : 65} status="active" showInfo={false} /><Text>后台正在生成和静态校验项目...</Text></div>}
            {currentVersion.error_message && <Alert type="error" showIcon message="生成失败" description={currentVersion.error_message} />}
            <div className="automation-workbench-grid">
              <aside className="workbench-assets-pane">
                <div className="pane-heading"><div><Text strong>资产与文件</Text><Text type="secondary">{manifestFiles.length} 个项目文件</Text></div></div>
                <div className="asset-summary"><Text type="secondary">当前资产</Text><Text strong ellipsis>{detailProject.name}</Text><Space size={6}>{statusTag(currentVersion.status)}<Text type="secondary">v{currentVersion.version_number}</Text></Space></div>
                <div className="asset-tree">{manifestFiles.length ? <Tree showIcon blockNode defaultExpandAll treeData={buildFileTree(manifestFiles)} onSelect={selectFile} /> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无生成文件" />}</div>
              </aside>

              <main className="workbench-editor-pane">
                <section className="code-preview-panel">
                  <div className="code-toolbar">
                    <span>{preview?.path || '选择文件预览'}</span>
                    <Space size={6}>
                      {preview && <Tag>{preview.language}</Tag>}
                      {preview && preview.path !== 'generation_manifest.json' && hasPermission('auto_test:create') && <Button size="small" type="primary" icon={<SaveOutlined />} loading={previewSaving} disabled={!previewDirty} onClick={() => void savePreview()}>保存为新版本</Button>}
                    </Space>
                  </div>
                  {previewLoading ? <Skeleton active paragraph={{ rows: 12 }} /> : preview ? (
                    <Editor height="520px" language={preview.language} theme="vs-dark" value={preview.content} onChange={(content) => setPreview({ ...preview, content: content || '' })} options={{ readOnly: preview.path === 'generation_manifest.json' || !hasPermission('auto_test:create'), minimap: { enabled: false }, fontSize: 13, wordWrap: 'on', automaticLayout: true }} />
                  ) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="从左侧文件树选择文件" />}
                </section>
                <section className="workbench-console">
                  <Tabs size="small" defaultActiveKey="output" items={[
                    { key: 'output', label: '执行输出', children: execution ? <div className="console-content"><Alert type={execution.status === 'passed' ? 'success' : execution.status === 'failed' || execution.status === 'infrastructure_error' ? 'error' : 'info'} showIcon message={`执行 #${execution.id} · ${execution.status}`} description={['queued', 'running'].includes(execution.status) ? '隔离容器正在准备或执行。' : `总计 ${execution.aggregate.total || 0}，通过 ${execution.aggregate.passed || 0}，失败 ${execution.aggregate.failed || 0}${execution.error_category ? `；${execution.error_category}` : ''}`} />{execution.result?.logs && <pre className="execution-log">{execution.result.logs}</pre>}</div> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="运行脚本后在此查看输出" /> },
                    { key: 'problems', label: `问题 ${(currentVersion.validation_results?.issues.length || 0) + (currentVersion.generation_manifest?.warnings.length || 0)}`, children: <div className="issue-list console-content">{currentVersion.validation_results?.issues.map((issue, index) => <Alert key={`validation-${index}`} type={issue.severity === 'error' ? 'error' : 'warning'} showIcon message={`${issue.code}${issue.file ? ` · ${issue.file}${issue.line ? `:${issue.line}` : ''}` : ''}`} description={issue.message} />)}{currentVersion.generation_manifest?.warnings.map((warning, index) => <Alert key={`warning-${index}`} type="warning" showIcon message={warning.code} description={warning.message} />)}{!currentVersion.validation_results?.issues.length && !currentVersion.generation_manifest?.warnings.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="当前版本没有校验问题" />}</div> },
                    { key: 'validation', label: '校验结果', children: currentVersion.validation_results ? <div className="validation-band compact-validation"><div><Text type="secondary">接口覆盖</Text><strong>{currentVersion.validation_results.summary.covered_operations}/{currentVersion.validation_results.summary.operations}</strong></div><div><Text type="secondary">测试函数</Text><strong>{currentVersion.test_count}</strong></div><div><Text type="secondary">Python 文件</Text><strong>{currentVersion.validation_results.summary.python_files}</strong></div><div><Text type="secondary">静态校验</Text><strong className={currentVersion.validation_results.status === 'passed' ? 'success-text' : 'error-text'}>{currentVersion.validation_results.status === 'passed' ? '通过' : '未通过'}</strong></div></div> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无校验结果" /> },
                  ]} />
                </section>
              </main>

              <aside className="workbench-context-pane">
                <Tabs size="small" defaultActiveKey="ai" items={[
                  { key: 'ai', label: 'AI', children: <div className="context-tab-content">
                    <div className="context-heading"><RobotOutlined /><div><Text strong>AI 修改脚本</Text><Text type="secondary">生成变更建议，确认后保存为新版本</Text></div></div>
                    {hasPermission('auto_test:generate') ? <><Input.TextArea rows={5} maxLength={8000} showCount value={aiChangePrompt} onChange={(event) => { setAIChangePrompt(event.target.value); setAIChangeProposal(null); }} placeholder="例如：登录接口遇到 429 时按 Retry-After 重试一次，并补充断言。" /><Button block type="primary" icon={<RobotOutlined />} loading={aiChanging} disabled={!aiChangePrompt.trim()} onClick={() => void requestAIChanges()}>生成变更建议</Button>{aiChangeProposal && <div className="ai-change-proposal"><Alert type="info" showIcon message={aiChangeProposal.explanation} description={`静态校验通过；参考了 ${aiChangeProposal.memories_used.length} 条已验证经验。`} />{aiChangeProposal.changes.map((change) => <div className="ai-change-file" key={change.path}><Text code>{change.path}</Text><Text type="secondary">{change.reason}</Text></div>)}<Button block type="primary" icon={<SaveOutlined />} loading={aiChanging} onClick={() => void applyAIChanges()}>确认并保存为新版本</Button></div>}</> : <Alert type="info" message="当前账号没有 AI 生成权限" />}
                    {(currentVersion.generation_manifest?.ai_skipped_operation_keys?.length || currentVersion.generation_manifest?.deduplication?.removed_scenarios) ? <Alert type="info" showIcon message="AI 场景优化" description={`基础用例已覆盖并跳过 AI：${currentVersion.generation_manifest?.ai_skipped_operation_keys?.length || 0} 个接口；移除可执行行为重复场景：${currentVersion.generation_manifest?.deduplication?.removed_scenarios || 0} 个。`} /> : null}
                    {currentVersion.generation_manifest?.ai_diagnostics?.length ? <Collapse ghost items={[{ key: 'ai-diagnostics', label: `AI 生成诊断 (${currentVersion.generation_manifest.ai_diagnostics.length})`, children: <div className="issue-list">{currentVersion.generation_manifest.ai_diagnostics.map((diagnostic) => { const repaired = diagnostic.success_mode === 'raw_json_repair'; const failed = !diagnostic.success_mode; return <Alert key={`ai-diagnostic-${diagnostic.batch}`} type={failed ? 'warning' : repaired ? 'info' : 'success'} showIcon message={`第 ${diagnostic.batch} 批：${repaired ? '兼容模式修复成功' : failed ? '已降级为基础用例' : '结构化生成成功'}`} description={diagnostic.attempts.map((attempt) => `${attempt.mode} · ${attempt.latency_ms}ms · ${attempt.result === 'success' ? '成功' : `${attempt.error_category}: ${attempt.error_summary}`}`).join('；')} />; })}</div> }]} /> : null}
                    {canRegenerate && hasPermission('auto_test:generate') && versionOperations.length > 0 && <Collapse ghost items={[{ key: 'regenerate', label: '定向重生成', children: <div><Checkbox.Group className="regenerate-list" value={regenerateKeys} onChange={(values) => setRegenerateKeys(values as string[])}>{versionOperations.map((operation) => <Checkbox value={operation.operation_key} key={operation.operation_key}><Tag color={methodColors[operation.method]}>{operation.method}</Tag>{operation.name}<code>{operation.path}</code></Checkbox>)}</Checkbox.Group><Input.TextArea rows={3} value={regenerateNote} onChange={(event) => setRegenerateNote(event.target.value)} maxLength={5000} placeholder="补充调整要求，请勿填写密钥或生产数据。" /><Button block type="primary" icon={<ReloadOutlined />} disabled={!regenerateKeys.length} loading={submitting} onClick={handleRegenerate}>创建新版本</Button></div> }]} />}
                  </div> },
                  { key: 'versions', label: `版本 ${versions.length}`, children: <div className="version-list">{versions.map((item) => <button type="button" className={item.id === currentVersion.id ? 'version-row active' : 'version-row'} key={item.id} onClick={() => selectVersion(item.id)}><span><strong>v{item.version_number}</strong>{statusTag(item.status)}</span><small>{dayjs(item.created_at).format('MM-DD HH:mm')}</small></button>)}</div> },
                  { key: 'checks', label: '校验', children: <div className="context-tab-content">{currentVersion.validation_results ? <><Alert type={currentVersion.validation_results.status === 'passed' ? 'success' : 'error'} showIcon message={currentVersion.validation_results.status === 'passed' ? '静态校验通过' : '静态校验未通过'} /><div className="check-metrics"><div><strong>{currentVersion.validation_results.summary.covered_operations}</strong><span>覆盖接口</span></div><div><strong>{currentVersion.test_count}</strong><span>测试函数</span></div><div><strong>{currentVersion.warning_count}</strong><span>警告</span></div></div></> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无校验结果" />}</div> },
                  { key: 'run', label: '执行', children: <div className="context-tab-content"><div className="context-heading"><PlayCircleOutlined /><div><Text strong>隔离执行</Text><Text type="secondary">选择环境后运行当前固定版本</Text></div></div>{execution && <Alert type={execution.status === 'passed' ? 'success' : execution.status === 'failed' || execution.status === 'infrastructure_error' ? 'error' : 'info'} showIcon message={`最近执行：${execution.status}`} description={execution.finished_at ? dayjs(execution.finished_at).format('YYYY-MM-DD HH:mm:ss') : '任务处理中'} />}{hasPermission('auto_test:execute') && <Button block type="primary" icon={<PlayCircleOutlined />} disabled={!['completed', 'generated_with_warnings'].includes(currentVersion.status)} onClick={() => void openExecution()}>运行当前版本</Button>}<Text type="secondary">版本 v{currentVersion.version_number} 将与环境修订号一起固定，保证结果可追溯。</Text></div> },
                ]} />
              </aside>
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
}
