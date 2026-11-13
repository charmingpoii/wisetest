import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Button,
  Checkbox,
  Drawer,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Tag,
  Tabs,
  Typography,
  Upload,
  message,
} from 'antd';
import type { UploadFile } from 'antd';
import {
  BuildOutlined,
  CodeOutlined,
  EditOutlined,
  FileTextOutlined,
  InboxOutlined,
  PlusOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  SaveOutlined,
  SafetyCertificateOutlined,
  SettingOutlined,
  UploadOutlined,
} from '@ant-design/icons';
import Editor from '@monaco-editor/react';
import '@/lib/monaco';
import dayjs from 'dayjs';
import { useLocation, useNavigate } from 'react-router-dom';

import {
  approveUIScriptVersion,
  applyUIScriptChangeset,
  buildUIScriptVersion,
  createUIEnvironment,
  createUIScriptSchedule,
  getUIScriptFile,
  getUIScriptTask,
  getUIArtifact,
  importUIScriptAsset,
  listUIScriptMemories,
  listUIScriptTasks,
  listUIEnvironments,
  listUIScriptAssets,
  proposeUIScriptAIChanges,
  publishUIScriptMemory,
  runUIScriptVersion,
  saveUIScriptMemory,
  updateUIEnvironment,
  type UIAutomationMemory,
  type UIEnvironmentProfile,
  type UIScriptAsset,
  type UIScriptAIChangeProposal,
  type UIScriptTask,
  type UIScriptVersion,
  type UIScenario,
  type UISchedule,
  type UIVersion,
  updateUIVersion,
} from '@/api/uiTest';

import './index.css';

const { Text } = Typography;

interface ScriptAssetsPanelProps {
  canCreateScenario: boolean;
  canImport: boolean;
  canBuild: boolean;
  canApprove: boolean;
  canExecute: boolean;
  canPublishMemory: boolean;
  canManageEnvironments: boolean;
  scenarios: UIScenario[];
  schedules: UISchedule[];
  onCreateProductionCase: () => void;
  autoFocusScenarioId?: number;
  onAutoFocusConsumed?: () => void;
  onManageScenarios: () => void;
  onManageSchedules: () => void;
  onDataChanged: () => Promise<void>;
}

interface ImportValues {
  name: string;
  entrypoint?: string;
  config_path?: string;
  execution_mode: 'standard' | 'pre_submit';
}

interface RunValues {
  environment_profile_id: number;
  timeout_seconds: number;
  retries: number;
  notify: boolean;
  recipients?: string;
}

interface ScriptScheduleValues extends RunValues {
  name: string;
  interval_minutes: number;
  timezone: string;
  recipients?: string;
}

interface EnvironmentValues {
  name: string;
  description?: string;
  variables_json: string;
  secrets_json: string;
  allowed_hosts: string;
}

const terminalStatuses = new Set(['passed', 'failed', 'infrastructure_error', 'cancelled', 'skipped_overlap']);

type GeneratedScriptSelection = {
  scenario: UIScenario;
  caseTitle: string;
  version: UIVersion;
};

function statusTag(status?: string) {
  const colors: Record<string, string> = {
    approved: 'success',
    passed: 'success',
    review_pending: 'warning',
    building: 'processing',
    running: 'processing',
    queued: 'processing',
    failed: 'error',
    build_failed: 'error',
    infrastructure_error: 'error',
    archived: 'default',
  };
  const labels: Record<string, string> = {
    draft: '草稿',
    building: '构建中',
    review_pending: '待审批',
    approved: '已审批',
    rejected: '已驳回',
    build_failed: '构建失败',
    queued: '排队中',
    running: '执行中',
    passed: '通过',
    failed: '失败',
    infrastructure_error: '环境异常',
    skipped_overlap: '跳过重叠',
    archived: '已归档',
  };
  return <Tag color={colors[status || ''] || 'default'}>{labels[status || ''] || status || '-'}</Tag>;
}

function latestVersion(asset: UIScriptAsset) {
  return asset.versions[asset.versions.length - 1];
}

export default function ScriptAssetsPanel({
  canCreateScenario,
  canImport,
  canBuild,
  canApprove,
  canExecute,
  canPublishMemory,
  canManageEnvironments,
  scenarios,
  schedules,
  onCreateProductionCase,
  autoFocusScenarioId,
  onAutoFocusConsumed,
  onManageScenarios,
  onManageSchedules,
  onDataChanged,
}: ScriptAssetsPanelProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const [assets, setAssets] = useState<UIScriptAsset[]>([]);
  const [environments, setEnvironments] = useState<UIEnvironmentProfile[]>([]);
  const [selectedAssetId, setSelectedAssetId] = useState<number>();
  const [selectedGeneratedScript, setSelectedGeneratedScript] = useState<GeneratedScriptSelection>();
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState('');
  const [importOpen, setImportOpen] = useState(false);
  const [importing, setImporting] = useState(false);
  const [fileList, setFileList] = useState<UploadFile[]>([]);
  const [sourceVersion, setSourceVersion] = useState<UIScriptVersion>();
  const [sourceAssetId, setSourceAssetId] = useState<number>();
  const [sourcePath, setSourcePath] = useState('');
  const [sourceText, setSourceText] = useState('');
  const [sourceOriginal, setSourceOriginal] = useState('');
  const [sourceLoading, setSourceLoading] = useState(false);
  const [sourceSaving, setSourceSaving] = useState(false);
  const [generatedManifestOpen, setGeneratedManifestOpen] = useState(false);
  const [generatedManifestText, setGeneratedManifestText] = useState('');
  const [generatedManifestSaving, setGeneratedManifestSaving] = useState(false);
  const [runVersion, setRunVersion] = useState<UIScriptVersion>();
  const [runTask, setRunTask] = useState<UIScriptTask>();
  const [runAssetId, setRunAssetId] = useState<number>();
  const [runSubmitting, setRunSubmitting] = useState(false);
  const [contextTab, setContextTab] = useState('ai');
  const [consoleTab, setConsoleTab] = useState('result');
  const [environmentOpen, setEnvironmentOpen] = useState(false);
  const [aiPrompt, setAIPrompt] = useState('');
  const [aiProposal, setAIProposal] = useState<UIScriptAIChangeProposal>();
  const [aiLoading, setAILoading] = useState(false);
  const [memories, setMemories] = useState<UIAutomationMemory[]>([]);
  const [evaluationOpen, setEvaluationOpen] = useState(false);
  const [memorySaving, setMemorySaving] = useState(false);
  const [executionHistory, setExecutionHistory] = useState<UIScriptTask[]>([]);
  const [scriptScheduleOpen, setScriptScheduleOpen] = useState(false);
  const [scheduleSaving, setScheduleSaving] = useState(false);
  const [environmentFormOpen, setEnvironmentFormOpen] = useState(false);
  const [editingEnvironment, setEditingEnvironment] = useState<UIEnvironmentProfile>();
  const [environmentSaving, setEnvironmentSaving] = useState(false);
  const [importForm] = Form.useForm<ImportValues>();
  const [runForm] = Form.useForm<RunValues>();
  const [memoryForm] = Form.useForm<{ problem: string; strategy: string }>();
  const [scriptScheduleForm] = Form.useForm<ScriptScheduleValues>();
  const [environmentForm] = Form.useForm<EnvironmentValues>();

  const selectedAsset = assets.find((asset) => asset.id === selectedAssetId);
  const activeVersion = sourceVersion || (selectedAsset ? latestVersion(selectedAsset) : undefined);
  const generatedVersion = selectedGeneratedScript?.version;
  const selectedAssetScheduleCount = selectedAsset
    ? schedules.filter((schedule) => selectedAsset.versions.some((version) => version.id === schedule.script_version_id)).length
    : 0;
  const filteredAssets = useMemo(() => {
    const keyword = search.trim().toLowerCase();
    if (!keyword) return assets;
    return assets.filter((asset) => asset.name.toLowerCase().includes(keyword));
  }, [assets, search]);
  const generatedScripts = useMemo(() => {
    const keyword = search.trim().toLowerCase();
    return scenarios.flatMap((scenario) => scenario.cases.flatMap((item) => {
      const version = item.versions[item.versions.length - 1];
      if (!version) return [];
      const text = `${scenario.name} ${item.title} ${version.source_code}`.toLowerCase();
      if (keyword && !text.includes(keyword)) return [];
      return [{ scenario, caseTitle: item.title, version }];
    }));
  }, [scenarios, search]);

  const openGeneratedScript = (selection: GeneratedScriptSelection) => {
    setSelectedGeneratedScript(selection);
    setSelectedAssetId(undefined);
    setSourceVersion(undefined);
    setSourceAssetId(undefined);
    setSourcePath(`generated/${selection.scenario.name}/${selection.caseTitle}.spec.ts`);
    setSourceText(selection.version.source_code);
    setSourceOriginal(selection.version.source_code);
    setSourceLoading(false);
    setRunVersion(undefined);
    setRunTask(undefined);
    setRunAssetId(undefined);
  };

  const openGeneratedManifest = () => {
    if (!generatedVersion) return;
    setGeneratedManifestText(JSON.stringify(generatedVersion.manifest, null, 2));
    setGeneratedManifestOpen(true);
  };

  const saveGeneratedManifest = async () => {
    if (!selectedGeneratedScript || !generatedVersion) return;
    let manifest: Record<string, any>;
    try {
      const parsed = JSON.parse(generatedManifestText);
      if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object') throw new Error('Manifest 必须是 JSON 对象');
      manifest = parsed;
    } catch (error) {
      message.error(error instanceof Error ? error.message : 'Manifest JSON 格式不正确');
      return;
    }
    setGeneratedManifestSaving(true);
    try {
      const nextVersion = await updateUIVersion(generatedVersion.case_id, generatedVersion.id, manifest);
      setSelectedGeneratedScript((current) => current ? {
        ...current,
        caseTitle: String(nextVersion.manifest.title || current.caseTitle),
        version: nextVersion,
      } : current);
      setSourcePath(`generated/${selectedGeneratedScript.scenario.name}/${String(nextVersion.manifest.title || selectedGeneratedScript.caseTitle)}.spec.ts`);
      setSourceText(nextVersion.source_code);
      setSourceOriginal(nextVersion.source_code);
      setGeneratedManifestOpen(false);
      message.success(`已保存为草稿版本 v${nextVersion.version_number}，请重新审核`);
      await onDataChanged();
    } finally {
      setGeneratedManifestSaving(false);
    }
  };

  useEffect(() => {
    if (!autoFocusScenarioId || selectedGeneratedScript) return;
    const scenario = scenarios.find((item) => item.id === autoFocusScenarioId);
    const generated = scenario?.cases
      .map((item) => {
        const version = item.versions[item.versions.length - 1];
        return version ? { scenario, caseTitle: item.title, version } : undefined;
      })
      .find((item): item is GeneratedScriptSelection => Boolean(item));
    if (!generated) return;
    openGeneratedScript(generated);
    onAutoFocusConsumed?.();
  }, [autoFocusScenarioId, onAutoFocusConsumed, scenarios, selectedGeneratedScript]);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const [assetData, environmentData] = await Promise.all([
        listUIScriptAssets(),
        canExecute ? listUIEnvironments() : Promise.resolve({ items: [] }),
      ]);
      const nextAssets = assetData.items || [];
      setAssets(nextAssets);
      setEnvironments(environmentData.items || []);
      setSelectedAssetId((current) => current && nextAssets.some((asset) => asset.id === current)
        ? current
        : nextAssets[0]?.id);
    } catch {
      // The request interceptor already reports the server error.
    } finally {
      setLoading(false);
    }
  }, [canExecute]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    const panel = new URLSearchParams(location.search).get('panel');
    if (panel === 'execution') setContextTab('execution');
    if (panel === 'environments') setEnvironmentOpen(true);
  }, [location.search]);

  useEffect(() => {
    setAIProposal(undefined);
    if (!selectedAssetId) {
      setMemories([]);
      setExecutionHistory([]);
      return;
    }
    Promise.all([listUIScriptMemories(selectedAssetId), listUIScriptTasks(selectedAssetId)])
      .then(([memoryData, taskData]) => {
        setMemories(memoryData.items || []);
        setExecutionHistory(taskData.items || []);
      })
      .catch(() => {
        setMemories([]);
        setExecutionHistory([]);
      });
  }, [selectedAssetId]);

  useEffect(() => {
    if (!runTask || !runAssetId || terminalStatuses.has(runTask.status)) return undefined;
    const timer = window.setInterval(async () => {
      try {
        const current = await getUIScriptTask(runAssetId, runTask.id);
        setRunTask(current);
        setExecutionHistory((items) => [current, ...items.filter((item) => item.id !== current.id)]);
        if (terminalStatuses.has(current.status)) window.clearInterval(timer);
      } catch {
        window.clearInterval(timer);
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [runAssetId, runTask]);

  const handleImport = async (values: ImportValues) => {
    const file = fileList[0]?.originFileObj;
    if (!file) {
      message.warning('请选择 Playwright 脚本或 ZIP 项目');
      return;
    }
    setImporting(true);
    try {
      const asset = await importUIScriptAsset({
        file,
        name: values.name,
        entrypoint: values.entrypoint?.trim() || undefined,
        config_path: values.config_path?.trim() || undefined,
        execution_mode: values.execution_mode || 'standard',
      });
      setAssets((current) => [asset, ...current.filter((item) => item.id !== asset.id)]);
      setSelectedAssetId(asset.id);
      setImportOpen(false);
      importForm.resetFields();
      setFileList([]);
      message.success('脚本已导入，下一步请构建并审批版本');
    } finally {
      setImporting(false);
    }
  };

  const buildVersion = async (asset: UIScriptAsset, version: UIScriptVersion) => {
    await buildUIScriptVersion(asset.id, version.id);
    message.success(`v${version.version_number} 已提交隔离构建`);
    await refresh();
  };

  const approveVersion = async (asset: UIScriptAsset, version: UIScriptVersion) => {
    await approveUIScriptVersion(asset.id, version.id);
    message.success(`v${version.version_number} 已审批，可执行`);
    await refresh();
  };

  const loadSource = async (assetId: number, version: UIScriptVersion, path: string) => {
    setSourcePath(path);
    setSourceText('');
    setSourceOriginal('');
    setSourceLoading(true);
    try {
      const result = await getUIScriptFile(assetId, version.id, path);
      setSourceText(result.source);
      setSourceOriginal(result.source);
    } finally {
      setSourceLoading(false);
    }
  };

  const openSource = async (asset: UIScriptAsset, version: UIScriptVersion) => {
    setSelectedGeneratedScript(undefined);
    setSourceAssetId(asset.id);
    setSourceVersion(version);
    await loadSource(asset.id, version, version.entrypoint);
  };

  useEffect(() => {
    const version = selectedAsset && latestVersion(selectedAsset);
    if (!selectedAsset || !version) {
      if (selectedGeneratedScript) return;
      setSourceVersion(undefined);
      setSourceAssetId(undefined);
      setSourcePath('');
      setSourceText('');
      return;
    }
    if (sourceAssetId !== selectedAsset.id || sourceVersion?.id !== version.id) {
      void openSource(selectedAsset, version);
    }
  // openSource deliberately reloads only when the selected asset/version identity changes.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedAssetId, selectedAsset?.versions.length, selectedGeneratedScript]);

  const saveSource = async () => {
    if (!sourceAssetId || !sourceVersion || !sourcePath || sourceText === sourceOriginal) return;
    setSourceSaving(true);
    try {
      const asset = await applyUIScriptChangeset(sourceAssetId, sourceVersion.id, {
        expected_source_hash: sourceVersion.source_hash,
        description: `在线修改 ${sourcePath}`,
        changes: [{ path: sourcePath, content: sourceText }],
      });
      const nextVersion = latestVersion(asset);
      setAssets((current) => current.map((item) => item.id === asset.id ? asset : item));
      setSourceVersion(nextVersion);
      setSourceOriginal(sourceText);
      message.success(`已保存为 v${nextVersion.version_number}，原版本保持不变`);
    } finally {
      setSourceSaving(false);
    }
  };

  const openRun = (asset: UIScriptAsset, version: UIScriptVersion) => {
    setRunAssetId(asset.id);
    setRunVersion(version);
    setRunTask(undefined);
    runForm.setFieldsValue({
      environment_profile_id: environments[0]?.id,
      timeout_seconds: 300,
      retries: 1,
      notify: false,
      recipients: '',
    });
  };

  const submitRun = async (values: RunValues) => {
    if (!runVersion || !runAssetId) return;
    setRunSubmitting(true);
    try {
      const task = await runUIScriptVersion(runAssetId, runVersion.id, {
        environment_profile_id: values.environment_profile_id,
        timeout_seconds: values.timeout_seconds,
        retries: values.retries,
        notify: values.notify,
        recipients: (values.recipients || '').split(',').map((item) => item.trim()).filter(Boolean),
      });
      setRunTask(task);
      setExecutionHistory((items) => [task, ...items.filter((item) => item.id !== task.id)]);
      setRunVersion(undefined);
      message.success('脚本任务已提交，结果会在当前面板更新');
    } finally {
      setRunSubmitting(false);
    }
  };

  const openReport = async () => {
    if (!runTask?.report_url) return;
    const popup = window.open('', '_blank');
    try {
      const blob = await getUIArtifact(runTask.report_url);
      const url = URL.createObjectURL(blob);
      if (popup) popup.location.href = url;
      else window.open(url, '_blank');
      window.setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch {
      popup?.close();
    }
  };

  const requestAIChanges = async () => {
    if (!selectedAsset || !activeVersion || !aiPrompt.trim()) return;
    setAILoading(true);
    try {
      const proposal = await proposeUIScriptAIChanges(selectedAsset.id, activeVersion.id, aiPrompt.trim());
      setAIProposal(proposal);
      message.success(`AI 已生成 ${proposal.changes.length} 项改动，请确认 diff`);
    } finally {
      setAILoading(false);
    }
  };

  const confirmAIChanges = async () => {
    if (!selectedAsset || !activeVersion || !aiProposal) return;
    setAILoading(true);
    try {
      const asset = await applyUIScriptChangeset(selectedAsset.id, activeVersion.id, {
        expected_source_hash: aiProposal.expected_source_hash,
        description: aiPrompt.trim(),
        changes: aiProposal.changes.map(({ path, content }) => ({ path, content })),
      });
      const nextVersion = latestVersion(asset);
      setAssets((items) => items.map((item) => item.id === asset.id ? asset : item));
      setAIProposal(undefined);
      await openSource(asset, nextVersion);
      setContextTab('validation');
      message.success(`已确认并保存为草稿 v${nextVersion.version_number}`);
    } finally {
      setAILoading(false);
    }
  };

  const saveExperience = async (values: { problem: string; strategy: string }) => {
    if (!runAssetId || !runTask) return;
    setMemorySaving(true);
    try {
      const memory = await saveUIScriptMemory(runAssetId, runTask.id, values);
      setMemories((items) => [memory, ...items]);
      setEvaluationOpen(false);
      memoryForm.resetFields();
      message.success('已通过三项门禁并沉淀为项目经验');
    } finally {
      setMemorySaving(false);
    }
  };

  const publishExperience = async (memory: UIAutomationMemory) => {
    if (!selectedAsset) return;
    const next = await publishUIScriptMemory(selectedAsset.id, memory.id);
    setMemories((items) => items.map((item) => item.id === next.id ? next : item));
    message.success('经验已发布到团队知识库');
  };

  const openScriptSchedule = () => {
    if (!selectedAsset || !activeVersion) return;
    scriptScheduleForm.setFieldsValue({
      name: `${selectedAsset.name} 定时回归`,
      environment_profile_id: environments[0]?.id,
      timeout_seconds: 300,
      retries: 1,
      interval_minutes: 1440,
      timezone: 'Asia/Shanghai',
      recipients: '',
    });
    setScriptScheduleOpen(true);
  };

  const saveScriptSchedule = async (values: ScriptScheduleValues) => {
    if (!selectedAsset || !activeVersion) return;
    setScheduleSaving(true);
    try {
      await createUIScriptSchedule(selectedAsset.id, activeVersion.id, {
        name: values.name,
        environment_profile_id: values.environment_profile_id,
        timeout_seconds: values.timeout_seconds,
        retries: values.retries,
        schedule: `@every ${values.interval_minutes * 60}`,
        timezone: values.timezone,
        enabled: true,
        recipients: (values.recipients || '').split(',').map((item) => item.trim()).filter(Boolean),
      });
      setScriptScheduleOpen(false);
      scriptScheduleForm.resetFields();
      await onDataChanged();
      message.success('脚本定时任务已创建');
    } finally {
      setScheduleSaving(false);
    }
  };

  const openEnvironmentForm = (environment?: UIEnvironmentProfile) => {
    setEditingEnvironment(environment);
    environmentForm.setFieldsValue({
      name: environment?.name || '',
      description: environment?.description || '',
      variables_json: JSON.stringify(environment?.variables || {}, null, 2),
      secrets_json: '{}',
      allowed_hosts: (environment?.allowed_hosts || []).join('\n'),
    });
    setEnvironmentFormOpen(true);
  };

  const saveEnvironment = async (values: EnvironmentValues) => {
    setEnvironmentSaving(true);
    try {
      const variables = JSON.parse(values.variables_json || '{}');
      const secrets = JSON.parse(values.secrets_json || '{}');
      if (Array.isArray(variables) || typeof variables !== 'object' || Array.isArray(secrets) || typeof secrets !== 'object') {
        throw new Error('环境变量和密钥必须是 JSON 对象');
      }
      const payload = {
        name: values.name,
        description: values.description,
        variables,
        secrets,
        allowed_hosts: values.allowed_hosts.split(/[\n,]/).map((item) => item.trim()).filter(Boolean),
      };
      const saved = editingEnvironment
        ? await updateUIEnvironment(editingEnvironment.id, payload)
        : await createUIEnvironment(payload);
      setEnvironments((items) => [saved, ...items.filter((item) => item.id !== saved.id)]);
      setEnvironmentFormOpen(false);
      environmentForm.resetFields();
      message.success(editingEnvironment ? '环境修订已更新' : '运行环境已创建');
    } catch (error) {
      if (error instanceof SyntaxError || (error instanceof Error && error.message.includes('JSON'))) message.error(error.message);
      else throw error;
    } finally {
      setEnvironmentSaving(false);
    }
  };

  return (
    <div className="ui-script-workspace">
      <header className="ui-workbench-toolbar">
        <div className="ui-workbench-title">
          <Typography.Title level={4}>UI 自动化工作台</Typography.Title>
          <Text type="secondary">Playwright · 资产版本化 · 隔离执行</Text>
        </div>
        <Space wrap>
          {canCreateScenario && <Button type="primary" icon={<PlusOutlined />} aria-label="生成 UI 用例" onClick={onCreateProductionCase}>生成 UI 用例</Button>}
          <Button onClick={onManageScenarios}>场景资产</Button>
          <Button onClick={onManageSchedules}>定时任务</Button>
          <Button icon={<ReloadOutlined />} onClick={() => void refresh()} loading={loading} aria-label="刷新工作台" />
          {canImport && <Button type="primary" icon={<UploadOutlined />} onClick={() => setImportOpen(true)}>导入脚本</Button>}
        </Space>
      </header>

      <div className="ui-automation-workbench" data-testid="ui-three-column-workbench">
        <aside className="ui-workbench-pane ui-assets-pane">
          <div className="ui-pane-heading"><Text strong>资产与文件</Text><Text type="secondary">{assets.length + generatedScripts.length}</Text></div>
          <Input.Search allowClear value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索资产" />
          <div className="ui-asset-section">
            <div className="ui-section-label"><span>AI 场景</span>{canCreateScenario && <Button type="text" size="small" onClick={onCreateProductionCase}>生成用例</Button>}</div>
            {generatedScripts.slice(0, 8).map((item) => (
              <button type="button" className={`ui-asset-row ${selectedGeneratedScript?.version.id === item.version.id ? 'active' : ''}`} key={`generated-script-${item.version.id}`} onClick={() => openGeneratedScript(item)}>
                <span className="ui-asset-icon">AI</span><span><b>{item.caseTitle}</b><small>{item.scenario.name} · R{item.scenario.revision} · {item.version.status}</small></span>
              </button>
            ))}
            {!generatedScripts.length && scenarios.slice(0, 5).map((scenario) => (
              <button type="button" className="ui-asset-row" key={`scenario-${scenario.id}`} onClick={onManageScenarios}>
                <span className="ui-asset-icon">AI</span><span><b>{scenario.name}</b><small>R{scenario.revision} · {scenario.status}</small></span>
              </button>
            ))}
            {!generatedScripts.length && !scenarios.length && <div className="ui-production-case-empty">
              <Text type="secondary" className="ui-empty-inline">暂无 AI 场景</Text>
              {canCreateScenario && <Button size="small" icon={<PlusOutlined />} onClick={onCreateProductionCase}>生产 UI 自动化用例</Button>}
            </div>}
          </div>
          <div className="ui-asset-section">
            <div className="ui-section-label"><span>脚本资产</span><Button type="text" size="small" disabled={!canImport} onClick={() => setImportOpen(true)}>导入</Button></div>
            {filteredAssets.map((asset) => {
              const version = latestVersion(asset);
              return <button type="button" className={`ui-asset-row ${asset.id === selectedAssetId ? 'active' : ''}`} key={asset.id} onClick={() => { setSelectedGeneratedScript(undefined); setSelectedAssetId(asset.id); }}>
                <span className="ui-asset-icon"><CodeOutlined /></span><span><b>{asset.name}</b><small>v{version?.version_number || 0} · {version?.status || 'draft'}</small></span>
              </button>;
            })}
            {!filteredAssets.length && <Text type="secondary" className="ui-empty-inline">暂无脚本资产</Text>}
          </div>
          {activeVersion && <div className="ui-file-tree">
            <div className="ui-section-label"><span>项目文件</span><small>{activeVersion.file_manifest.length}</small></div>
            {activeVersion.file_manifest.map((file) => (
              <button type="button" className={file.path === sourcePath ? 'active' : ''} key={file.path} title={file.path} onClick={() => sourceAssetId && void loadSource(sourceAssetId, activeVersion, file.path)}>
                <FileTextOutlined /><span>{file.path}</span>
              </button>
            ))}
          </div>}
          {generatedVersion && <div className="ui-file-tree">
            <div className="ui-section-label"><span>场景脚本</span><small>1</small></div>
            <button type="button" className="active" title={sourcePath}><FileTextOutlined /><span>{sourcePath}</span></button>
          </div>}
        </aside>

        <main className="ui-workbench-pane ui-editor-pane">
          <div className="ui-editor-header">
            <div><Text strong>{sourcePath || '选择脚本文件'}</Text>{activeVersion && <Text type="secondary">v{activeVersion.version_number} · {activeVersion.execution_mode === 'pre_submit' ? '申请前巡检' : '标准执行'} · {activeVersion.source_hash.slice(0, 8)}</Text>}{generatedVersion && <Text type="secondary">场景生成 · v{generatedVersion.version_number}</Text>}</div>
            <Space size={6}>
              {(activeVersion || generatedVersion) && statusTag((activeVersion || generatedVersion)?.status)}
              {generatedVersion && canCreateScenario && ['draft', 'review_pending', 'rejected'].includes(generatedVersion.status) && <Button size="small" icon={<EditOutlined />} onClick={openGeneratedManifest}>编辑草稿</Button>}
              <Button type="primary" size="small" icon={<SaveOutlined />} loading={sourceSaving} disabled={Boolean(generatedVersion) || !canImport || sourceLoading || !activeVersion || sourceText === sourceOriginal} onClick={() => void saveSource()}>保存为草稿版本</Button>
            </Space>
          </div>
          <div className="ui-script-editor">
            {sourceLoading ? <div className="ui-script-source-loading">正在读取文件...</div> : <Editor
              height="100%"
              language={sourcePath.endsWith('.json') ? 'json' : sourcePath.endsWith('.ts') ? 'typescript' : 'javascript'}
              theme="vs-dark"
              value={sourceText}
              onChange={(value) => setSourceText(value || '')}
              options={{ readOnly: Boolean(generatedVersion) || !canImport || !activeVersion, minimap: { enabled: false }, fontSize: 13, wordWrap: 'on', automaticLayout: true, scrollBeyondLastLine: false }}
            />}
          </div>
          <Tabs className="ui-console-tabs" size="small" activeKey={consoleTab} onChange={setConsoleTab} items={[
            { key: 'result', label: '结果', children: runTask ? <div className="ui-console-content"><Space wrap>{statusTag(runTask.status)}<Text>任务 #{runTask.id}</Text><Text type="secondary">通过 {runTask.aggregate.passed || 0} / {runTask.aggregate.total || 0}</Text><Text type="secondary">邮件通知：{runTask.notification_status || '未启用'}</Text>{runTask.report_url && <Button type="link" size="small" onClick={() => void openReport()}>查看报告</Button>}</Space></div> : <div className="ui-console-empty">尚未执行当前版本</div> },
            { key: 'problems', label: '问题', children: <pre className="ui-console-code">{JSON.stringify(activeVersion?.validation_results || {}, null, 2)}</pre> },
            { key: 'logs', label: '日志', children: <pre className="ui-console-code">{runTask?.run ? JSON.stringify(runTask.run, null, 2) : '暂无执行日志'}</pre> },
            { key: 'artifacts', label: '产物', children: <div className="ui-console-content">{runTask?.report_url ? <Button icon={<FileTextOutlined />} onClick={() => void openReport()}>打开 HTML 报告</Button> : <Text type="secondary">暂无报告或追踪产物</Text>}</div> },
          ]} />
        </main>

        <aside className="ui-workbench-pane ui-context-pane">
          <Tabs activeKey={contextTab} onChange={setContextTab} items={[
            { key: 'ai', label: 'AI 助手', children: <div className="ui-context-content">
              <div className="ui-ai-note"><b>基于已验证经验生成改动</b><span>检索当前项目和已发布团队经验，先展示 diff，确认后才创建草稿版本。</span></div>
              <Input.TextArea rows={5} value={aiPrompt} onChange={(event) => setAIPrompt(event.target.value)} placeholder="描述希望 AI 修改或补充的测试行为" />
              <Button type="primary" block loading={aiLoading} disabled={!activeVersion || aiPrompt.trim().length < 3} onClick={() => void requestAIChanges()}>检索经验并生成 diff</Button>
              {aiProposal && <div className="ui-ai-proposal">
                <Text strong>{aiProposal.explanation}</Text>
                <Space size={4} wrap><Tag color="success">静态预检通过</Tag><Tag>{aiProposal.memories_used.length} 条经验</Tag></Space>
                {aiProposal.changes.map((change) => <div className="ui-diff-row" key={change.path}><code>{change.content === null ? 'D' : '+'} {change.path}</code><small>{change.reason}</small></div>)}
                <Button type="primary" block loading={aiLoading} onClick={() => void confirmAIChanges()}>确认 diff 并创建草稿</Button>
              </div>}
              <div className="ui-memory-list"><div className="ui-section-label"><span>经验检索范围</span><small>{memories.length}</small></div>{memories.slice(0, 4).map((memory) => <div className="ui-memory-row" key={memory.id}><div><Space size={4}><Tag color={memory.scope === 'team' ? 'blue' : 'default'}>{memory.scope === 'team' ? '团队' : '项目'}</Tag><Tag>{memory.vector_status}</Tag></Space><Text strong ellipsis={{ tooltip: memory.problem }}>{memory.problem}</Text><Text type="secondary" ellipsis={{ tooltip: memory.strategy }}>{memory.strategy}</Text></div>{canPublishMemory && memory.scope === 'project' && <Button type="link" size="small" onClick={() => void publishExperience(memory)}>发布</Button>}</div>)}</div>
            </div> },
            { key: 'versions', label: '版本', children: <div className="ui-context-content ui-version-list">{selectedAsset?.versions.slice().reverse().map((version) => <button type="button" key={version.id} className={version.id === activeVersion?.id ? 'active' : ''} onClick={() => selectedAsset && void openSource(selectedAsset, version)}><span><b>v{version.version_number}</b>{statusTag(version.status)}</span><small>{dayjs(version.created_at).format('MM-DD HH:mm')}</small></button>) || <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} />}</div> },
            { key: 'validation', label: '校验', children: <div className="ui-context-content"><div className="ui-gate-row"><span>执行模式</span><Tag color={activeVersion?.execution_mode === 'pre_submit' ? 'warning' : 'default'}>{activeVersion?.execution_mode === 'pre_submit' ? '申请前巡检' : '标准执行'}</Tag></div><div className="ui-gate-row"><span>导入静态校验</span><Tag color={(activeVersion?.validation_results || {}).import === 'passed' ? 'success' : 'default'}>{(activeVersion?.validation_results || {}).import || '未运行'}</Tag></div><div className="ui-gate-row"><span>隔离构建</span><Tag color={(activeVersion?.validation_results || {}).build === 'passed' ? 'success' : 'default'}>{(activeVersion?.validation_results || {}).build || '未运行'}</Tag></div>{activeVersion?.execution_mode === 'pre_submit' && <div className="ui-gate-row"><span>提交动作防护</span><Tag color={(activeVersion?.validation_results || {}).pre_submit_guard === 'passed' ? 'success' : 'default'}>{(activeVersion?.validation_results || {}).pre_submit_guard || '待构建'}</Tag></div>}<div className="ui-gate-row"><span>人工审批</span>{statusTag(activeVersion?.status)}</div>{activeVersion && canBuild && ['draft', 'rejected', 'build_failed'].includes(activeVersion.status) && <Button icon={<BuildOutlined />} block onClick={() => selectedAsset && buildVersion(selectedAsset, activeVersion)}>隔离构建</Button>}{activeVersion && canApprove && activeVersion.status === 'review_pending' && <Button type="primary" icon={<SafetyCertificateOutlined />} block onClick={() => selectedAsset && approveVersion(selectedAsset, activeVersion)}>审批版本</Button>}</div> },
            { key: 'execution', label: '执行', children: <div className="ui-context-content">
              <div className="ui-gate-row"><span>可用环境</span><b>{environments.length}</b></div>
              <div className="ui-gate-row"><span>脚本定时任务</span><b>{selectedAssetScheduleCount}</b></div>
              <Button icon={<SettingOutlined />} block onClick={() => navigate('/auto-test/environments')}>环境配置</Button>
              <Button block disabled={!canExecute || !activeVersion || activeVersion.status !== 'approved' || !environments.length} onClick={openScriptSchedule}>新建定时任务</Button>
              <Button type="primary" icon={<PlayCircleOutlined />} block disabled={!canExecute || !activeVersion || activeVersion.status !== 'approved' || !environments.length} onClick={() => selectedAsset && activeVersion && openRun(selectedAsset, activeVersion)}>执行当前版本</Button>
              <div className="ui-execution-history">
                <div className="ui-section-label"><span>执行记录</span><Button type="text" size="small" onClick={() => navigate('/auto-test/executions')}>全部任务</Button></div>
                {executionHistory.slice(0, 8).map((item) => <button type="button" key={item.id} onClick={() => { setRunTask(item); setRunAssetId(selectedAsset?.id); setConsoleTab('result'); }}><span>{statusTag(item.status)}<b>#{item.id}</b></span><small>{dayjs(item.created_at).format('MM-DD HH:mm')}</small></button>)}
                {!executionHistory.length && <Text type="secondary">暂无执行记录</Text>}
              </div>
              {runTask?.status === 'passed' && <Button size="small" onClick={() => setEvaluationOpen(true)}>评价并沉淀经验</Button>}
            </div> },
          ]} />
        </aside>
      </div>

      <Drawer
        title="导入 Playwright 脚本"
        open={importOpen}
        width={Math.min(520, window.innerWidth * 0.92)}
        onClose={() => { setImportOpen(false); setFileList([]); }}
        extra={<Button type="primary" loading={importing} onClick={() => importForm.submit()}>导入</Button>}
      >
        <Form form={importForm} layout="vertical" onFinish={handleImport}>
          <Form.Item name="name" label="资产名称" rules={[{ required: true, message: '请输入资产名称' }]}>
            <Input placeholder="例如：商城登录回归" />
          </Form.Item>
          <Form.Item label="脚本或项目 ZIP" required>
            <Upload.Dragger
              accept=".zip,.js,.ts,.mjs,.cjs"
              maxCount={1}
              fileList={fileList}
              beforeUpload={() => false}
              onChange={(info) => setFileList(info.fileList.slice(-1))}
              onRemove={() => { setFileList([]); return true; }}
              height={148}
            >
              <p className="ant-upload-drag-icon"><InboxOutlined /></p>
              <p className="ant-upload-text">点击或拖拽文件到这里</p>
              <p className="ant-upload-hint">支持单文件脚本和包含 package-lock.json 的 Playwright 项目 ZIP</p>
            </Upload.Dragger>
          </Form.Item>
          <Form.Item name="entrypoint" label="入口文件（ZIP 可选）">
            <Input placeholder="例如：tests/login.spec.ts" />
          </Form.Item>
          <Form.Item name="config_path" label="Playwright 配置（可选）">
            <Input placeholder="例如：playwright.config.ts" />
          </Form.Item>
          <Form.Item name="execution_mode" label="执行模式" initialValue="standard" rules={[{ required: true }]}>
            <Select options={[{ value: 'standard', label: '标准执行' }, { value: 'pre_submit', label: '申请前巡检（禁止提交）' }]} />
          </Form.Item>
        </Form>
      </Drawer>

      <Drawer title="环境配置" open={environmentOpen} width={Math.min(720, window.innerWidth * 0.94)} onClose={() => { setEnvironmentOpen(false); if (new URLSearchParams(location.search).get('panel') === 'environments') navigate('/auto-test/ui'); }}>
        <div className="ui-environment-summary">
          <div className="ui-environment-toolbar"><Text type="secondary">环境变量、密钥和允许访问的主机按修订固定到每次隔离执行。</Text>{canManageEnvironments && <Button type="primary" onClick={() => openEnvironmentForm()}>新建环境</Button>}</div>
          {environments.map((environment) => <div className="ui-environment-row" key={environment.id}><div><Text strong>{environment.name}</Text><Text type="secondary">r{environment.revision} · {environment.allowed_hosts.join(', ')}</Text></div><Space><Tag color="success">可用</Tag>{canManageEnvironments && <Button size="small" onClick={() => openEnvironmentForm(environment)}>编辑</Button>}</Space></div>)}
          {!environments.length && <Empty description="暂无已审批运行环境" />}
        </div>
      </Drawer>

      <Modal title="运行环境" open={environmentFormOpen} onCancel={() => setEnvironmentFormOpen(false)} onOk={() => environmentForm.submit()} confirmLoading={environmentSaving} okText="保存环境">
        <Form form={environmentForm} layout="vertical" onFinish={saveEnvironment}>
          <Form.Item name="name" label="环境名称" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="description" label="描述"><Input /></Form.Item>
          <Form.Item name="allowed_hosts" label="允许访问的主机" rules={[{ required: true }]}><Input.TextArea rows={3} placeholder={'test.example.com\napi.example.com'} /></Form.Item>
          <Form.Item name="variables_json" label="环境变量" rules={[{ required: true }]}><Input.TextArea rows={4} spellCheck={false} /></Form.Item>
          <Form.Item name="secrets_json" label="新增或更新密钥" rules={[{ required: true }]}><Input.TextArea rows={3} spellCheck={false} /></Form.Item>
        </Form>
      </Modal>

      <Modal title="新建脚本定时任务" open={scriptScheduleOpen} onCancel={() => setScriptScheduleOpen(false)} onOk={() => scriptScheduleForm.submit()} confirmLoading={scheduleSaving} okText="创建任务">
        <Form form={scriptScheduleForm} layout="vertical" onFinish={saveScriptSchedule}>
          <Form.Item name="name" label="任务名称" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="environment_profile_id" label="运行环境" rules={[{ required: true }]}><Select options={environments.map((item) => ({ label: `${item.name} (r${item.revision})`, value: item.id }))} /></Form.Item>
          <Form.Item name="interval_minutes" label="执行间隔（分钟）" rules={[{ required: true }]}><InputNumber min={1} max={525600} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="timezone" label="时区" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="timeout_seconds" label="超时（秒）" rules={[{ required: true }]}><InputNumber min={10} max={1800} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="retries" label="失败重试次数" rules={[{ required: true }]}><InputNumber min={0} max={3} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="recipients" label="通知邮箱"><Input placeholder="qa@example.com" /></Form.Item>
        </Form>
      </Modal>

      <Modal
        title={runVersion ? `运行 v${runVersion.version_number}` : '运行脚本'}
        open={Boolean(runVersion)}
        onCancel={() => { setRunVersion(undefined); setRunTask(undefined); }}
        onOk={() => runForm.submit()}
        confirmLoading={runSubmitting}
        okText="提交运行"
      >
        <Form form={runForm} layout="vertical" onFinish={submitRun}>
          <Form.Item name="environment_profile_id" label="运行环境" rules={[{ required: true, message: '请选择运行环境' }]}>
            <Select
              placeholder={environments.length ? '选择已审批的环境' : '暂无可用环境'}
              options={environments.map((environment) => ({
                label: `${environment.name}  (r${environment.revision})`,
                value: environment.id,
              }))}
            />
          </Form.Item>
          <Form.Item name="timeout_seconds" label="超时（秒）" rules={[{ required: true }]}>
            <InputNumber min={10} max={1800} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="retries" label="失败重试次数" rules={[{ required: true }]}>
            <InputNumber min={0} max={3} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="notify" valuePropName="checked">
            <Checkbox>任务完成后发送邮件</Checkbox>
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(previous, current) => previous.notify !== current.notify}>
            {({ getFieldValue }) => getFieldValue('notify') ? <Form.Item name="recipients" label="通知邮箱" rules={[{ required: true, message: '请输入至少一个邮箱地址' }]}>
              <Input placeholder="qa@example.com，多个邮箱用逗号分隔" />
            </Form.Item> : null}
          </Form.Item>
          <Text type="secondary">任务会固定当前脚本版本和环境修订。环境发生变化时，平台会要求重新创建任务。</Text>
        </Form>
      </Modal>
      <Modal
        title="人工评价与经验沉淀"
        open={evaluationOpen}
        onCancel={() => setEvaluationOpen(false)}
        onOk={() => memoryForm.submit()}
        confirmLoading={memorySaving}
        okText="通过评价并沉淀"
      >
        <div className="ui-memory-gates">
          <Tag color="success">静态校验通过</Tag>
          <Tag color="success">隔离执行通过</Tag>
          <Tag color="processing">等待人工评价</Tag>
        </div>
        <Form form={memoryForm} layout="vertical" onFinish={saveExperience}>
          <Form.Item name="problem" label="解决的问题" rules={[{ required: true, min: 3 }]}>
            <Input.TextArea rows={3} placeholder="描述本次脚本改动解决了什么问题" />
          </Form.Item>
          <Form.Item name="strategy" label="可复用策略" rules={[{ required: true, min: 3 }]}>
            <Input.TextArea rows={5} placeholder="记录可被相似问题复用的定位方法和修改策略" />
          </Form.Item>
        </Form>
      </Modal>
      <Modal
        title="编辑 UI 自动化草稿 Manifest"
        open={generatedManifestOpen}
        onCancel={() => setGeneratedManifestOpen(false)}
        onOk={() => void saveGeneratedManifest()}
        confirmLoading={generatedManifestSaving}
        okText="保存为新草稿版本"
        width={900}
      >
        <Typography.Paragraph type="secondary">可修改 URL、步骤和断言。保存后会创建新的待审核版本，已审核版本保持不变。</Typography.Paragraph>
        <Input.TextArea
          value={generatedManifestText}
          onChange={(event) => setGeneratedManifestText(event.target.value)}
          autoSize={{ minRows: 18, maxRows: 32 }}
          spellCheck={false}
          style={{ fontFamily: 'ui-monospace, SFMono-Regular, Consolas, monospace' }}
        />
      </Modal>
    </div>
  );
}
