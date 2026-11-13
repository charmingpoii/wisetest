import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Button,
  Card,
  Checkbox,
  Collapse,
  Descriptions,
  Divider,
  Drawer,
  Empty,
  Form,
  Input,
  InputNumber,
  List,
  Modal,
  Progress,
  Select,
  Space,
  Spin,
  Switch,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd';
import {
  CheckCircleOutlined,
  ClockCircleOutlined,
  CodeOutlined,
  DeleteOutlined,
  EditOutlined,
  FileSearchOutlined,
  PlayCircleOutlined,
  PlusOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';

import {
  approveBaselineCandidate,
  approveVersion,
  archiveScenario,
  archiveUISchedule,
  batchApproveVersions,
  createExecutionTask,
  createScenario,
  createUISchedule,
  generateScenario,
  getExecutionTask,
  getScenario,
  getUIArtifact,
  listScenarios,
  listUISchedules,
  runUIScheduleNow,
  toggleUISchedule,
  updateScenario,
  updateUISchedule,
  type UICase,
  type UIExecutionTask,
  type UIScenario,
  type UISchedule,
  type UIVersion,
  type UIAgentGenerator,
} from '@/api/uiTest';
import PageHeader from '@/components/PageHeader';
import { useAuthStore } from '@/stores/authStore';
import { behaviorChanged, partitionScenarioCases } from './lifecycle';
import ScriptAssetsPanel from './ScriptAssetsPanel';
import './index.css';

const { Text, Paragraph } = Typography;
const terminalTaskStatuses = ['passed', 'failed', 'infrastructure_error', 'baseline_pending', 'cancelled'];

function taskPollingComplete(task: UIExecutionTask) {
  return terminalTaskStatuses.includes(task.status) && task.notification_status !== 'pending';
}

function statusTag(value?: string) {
  const color: Record<string, string> = {
    passed: 'success',
    approved: 'success',
    failed: 'error',
    infrastructure_error: 'error',
    review_pending: 'warning',
    generating: 'processing',
    running: 'processing',
    baseline_pending: 'warning',
    archived: 'default',
  };
  const label: Record<string, string> = {
    draft: '草稿',
    generating: '生成中',
    review_pending: '待审批',
    approved: '已审批',
    rejected: '已驳回',
    queued: '排队中',
    running: '执行中',
    passed: '通过',
    failed: '失败',
    infrastructure_error: '执行环境异常',
    baseline_pending: '基线待审批',
    cancelled: '已取消',
    archived: '已归档',
  };
  return <Tag color={color[value || ''] || 'default'}>{label[value || ''] || value || '-'}</Tag>;
}

export default function UITestManage() {
  const hasPermission = useAuthStore((state) => state.hasPermission);
  const [scenarios, setScenarios] = useState<UIScenario[]>([]);
  const [schedules, setSchedules] = useState<UISchedule[]>([]);
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<UIScenario | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [createEntry, setCreateEntry] = useState<'workbench' | 'manager'>('manager');
  const [autoFocusScenarioId, setAutoFocusScenarioId] = useState<number>();
  const [editOpen, setEditOpen] = useState(false);
  const [scheduleOpen, setScheduleOpen] = useState(false);
  const [editingSchedule, setEditingSchedule] = useState<UISchedule | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm();
  const [editForm] = Form.useForm();
  const [scheduleForm] = Form.useForm();
  const [selectedVersions, setSelectedVersions] = useState<number[]>([]);
  const [task, setTask] = useState<UIExecutionTask | null>(null);
  const [sourceVersion, setSourceVersion] = useState<UIVersion | null>(null);
  const [managerOpen, setManagerOpen] = useState(false);
  const [managerSection, setManagerSection] = useState<'scenarios' | 'schedules'>('scenarios');
  const selectedId = selected?.id;
  const canViewScripts = hasPermission('ui_test:script_view');
  const canCreateScenario = hasPermission(['ui_test:create', 'ui_test:generate']);
  const canImportScripts = hasPermission('ui_test:script_import');
  const canBuildScripts = hasPermission('ui_test:script_build');
  const canApproveScripts = hasPermission('ui_test:script_approve');
  const canExecuteScripts = hasPermission('ui_test:script_execute');
  const canPublishMemory = hasPermission('automation_memory:publish');
  const canManageEnvironments = hasPermission('ui_test:environment_manage');

  const openCreateScenario = (entry: 'workbench' | 'manager') => {
    setCreateEntry(entry);
    setCreateOpen(true);
  };

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const [scenarioData, scheduleData] = await Promise.all([listScenarios(showArchived), listUISchedules(showArchived)]);
      setScenarios(scenarioData.items || []);
      setSchedules(scheduleData.items || []);
      if (selectedId) {
        const current = await getScenario(selectedId);
        setSelected(current);
      }
    } finally {
      setLoading(false);
    }
  }, [selectedId, showArchived]);

  useEffect(() => { refresh(); }, [refresh]);

  useEffect(() => {
    if (!selected || selected.status !== 'generating') return;
    const timer = window.setInterval(async () => {
      const current = await getScenario(selected.id);
      setSelected(current);
      setScenarios((items) => items.map((item) => item.id === current.id ? current : item));
      if (current.status !== 'generating') window.clearInterval(timer);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [selected]);

  useEffect(() => {
    if (!task || taskPollingComplete(task)) return;
    const timer = window.setInterval(async () => {
      const current = await getExecutionTask(task.id);
      setTask(current);
      if (taskPollingComplete(current)) window.clearInterval(timer);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [task]);

  const cases = useMemo(() => selected?.cases || [], [selected?.cases]);
  const { current: currentCases, historical: historicalCases } = useMemo(
    () => partitionScenarioCases(cases, selected?.revision || 1),
    [cases, selected?.revision],
  );
  const pendingVersions = currentCases
    .map((item) => item.versions[item.versions.length - 1])
    .filter((version) => version && version.status === 'review_pending');

  useEffect(() => {
    const currentVersionIds = new Set(
      currentCases.flatMap((item) => item.versions.map((version) => version.id)),
    );
    setSelectedVersions((values) => values.filter((id) => currentVersionIds.has(id)));
  }, [currentCases, selected?.id, selected?.revision]);
  const handleCreate = async (values: { name: string; url: string; scenario_description: string; recipients?: string; auth_username?: string; auth_password?: string; generator: UIAgentGenerator }) => {
    setSubmitting(true);
    try {
      const scenario = await createScenario({
        name: values.name,
        url: values.url,
        scenario_description: values.scenario_description,
        recipients: (values.recipients || '').split(',').map((item) => item.trim()).filter(Boolean),
        auth_username: values.auth_username?.trim() || null,
        auth_password: values.auth_password || null,
      });
      await generateScenario(scenario.id, values.generator);
      message.success('场景已创建，正在生成 UI 用例草稿');
      setAutoFocusScenarioId(scenario.id);
      setCreateOpen(false);
      form.resetFields();
      const detail = await getScenario(scenario.id);
      setSelected(detail);
      await refresh();
    } finally {
      setSubmitting(false);
    }
  };

  const openScenarioEdit = () => {
    if (!selected) return;
    editForm.setFieldsValue({
      name: selected.name,
      url: selected.url,
      scenario_description: selected.scenario_description,
      recipients: selected.recipients.join(','),
      auth_username: '',
      auth_password: '',
      clear_credentials: false,
    });
    setEditOpen(true);
  };

  const saveScenarioEdit = async (values: { name: string; url: string; scenario_description: string; recipients?: string; auth_username?: string; auth_password?: string; clear_credentials?: boolean }) => {
    if (!selected) return;
    setSubmitting(true);
    try {
      const payload = {
        name: values.name,
        url: values.url,
        scenario_description: values.scenario_description,
        recipients: (values.recipients || '').split(',').map((item) => item.trim()).filter(Boolean),
        ...(values.clear_credentials ? { clear_credentials: true } : {}),
        ...(values.auth_username && values.auth_password ? {
          auth_username: values.auth_username.trim(),
          auth_password: values.auth_password,
        } : {}),
      };
      const updated = await updateScenario(selected.id, payload);
      setSelected(updated);
      setEditOpen(false);
      editForm.resetFields();
      message.success(behaviorChanged(selected, payload) ? '场景已更新，请重新生成并审批当前修订' : '场景设置已更新');
      await refresh();
    } finally {
      setSubmitting(false);
    }
  };

  const handleScenarioEdit = async (values: { name: string; url: string; scenario_description: string; recipients?: string; auth_username?: string; auth_password?: string; clear_credentials?: boolean }) => {
    if (!selected) return;
    if (!behaviorChanged(selected, values)) {
      await saveScenarioEdit(values);
      return;
    }
    Modal.confirm({
      title: '更新测试行为？',
      content: 'URL 或业务场景描述发生变化。保存后旧用例转为历史版本，需重新生成并审批才能执行。',
      okText: '保存并创建新修订',
      cancelText: '取消',
      onOk: () => saveScenarioEdit(values),
    });
  };

  const confirmArchiveScenario = () => {
    if (!selected) return;
    Modal.confirm({
      title: `归档场景「${selected.name}」？`,
      content: '归档后相关定时任务将停用，历史执行任务和报告仍会保留。',
      okText: '归档',
      okButtonProps: { danger: true },
      cancelText: '取消',
      onOk: async () => {
        const archived = await archiveScenario(selected.id);
        setSelected(archived);
        setSelectedVersions([]);
        message.success('场景已归档');
        await refresh();
      },
    });
  };

  const handleApprove = async (item: UICase, version: UIVersion) => {
    await approveVersion(item.id, version.id);
    message.success(`用例「${item.title}」脚本已审批`);
    setSelected(await getScenario(item.scenario_id));
  };

  const regenerateScenario = async () => {
    if (!selected) return;
    await generateScenario(selected.id, 'deepseek');
    const current = await getScenario(selected.id);
    setSelected(current);
    setScenarios((items) => items.map((item) => item.id === current.id ? current : item));
    message.success('已提交当前修订的用例生成任务');
  };

  const approveCandidate = async (caseRunId: number, checkpointId: number) => {
    if (!task || !selected) return;
    await approveBaselineCandidate(task.id, caseRunId, checkpointId);
    message.success('截图基线已批准，后续任务将使用该基线断言');
    setSelected(await getScenario(selected.id));
  };

  const approveAllDrafts = async () => {
    if (!selected || !pendingVersions.length) return;
    await batchApproveVersions(selected.id, pendingVersions.map((version) => version.id));
    message.success(`已批量审批 ${pendingVersions.length} 个用例脚本`);
    setSelected(await getScenario(selected.id));
  };

  const openProtectedArtifact = async (path?: string) => {
    if (!path) return;
    const popup = window.open('', '_blank');
    try {
      const blob = await getUIArtifact(path);
      const url = URL.createObjectURL(blob);
      if (popup) popup.location.href = url;
      else window.open(url, '_blank');
      window.setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (error) {
      popup?.close();
      throw error;
    }
  };

  const runTask = async () => {
    if (!selected || !selectedVersions.length) {
      message.warning('请选择至少一个已审批用例');
      return;
    }
    const created = await createExecutionTask({
      scenario_id: selected.id,
      name: `${selected.name} ${dayjs().format('YYYY-MM-DD HH:mm')}`,
      case_version_ids: selectedVersions,
      notify: selected.recipients.length > 0,
    });
    setTask(created);
    message.success('执行任务已提交，完成后统一生成报告并发送邮件');
  };

  const saveSchedule = async (values: { name: string; interval_minutes: number; timezone: string; recipients?: string; enabled?: boolean }) => {
    const schedulePayload = {
      name: values.name,
      schedule: `@every ${values.interval_minutes * 60}`,
      timezone: values.timezone,
      recipients: (values.recipients || '').split(',').map((value) => value.trim()).filter(Boolean),
    };
    if (editingSchedule) {
      await updateUISchedule(editingSchedule.id, { ...schedulePayload, enabled: values.enabled });
      message.success('定时任务已更新');
    } else {
      if (!selected || !selectedVersions.length) return;
      await createUISchedule({
        scenario_id: selected.id,
        case_version_ids: selectedVersions,
        ...schedulePayload,
      });
      message.success('定时任务已创建');
    }
    setScheduleOpen(false);
    setEditingSchedule(null);
    scheduleForm.resetFields();
    await refresh();
  };

  const openScheduleEdit = (item: UISchedule) => {
    setEditingSchedule(item);
    scheduleForm.setFieldsValue({
      name: item.name,
      interval_minutes: Math.max(1, Math.round((item.interval_seconds || 60) / 60)),
      timezone: item.timezone,
      recipients: item.recipients.join(','),
      enabled: item.enabled,
    });
    setScheduleOpen(true);
  };

  const toggleSchedule = async (item: UISchedule, enabled: boolean) => {
    await toggleUISchedule(item.id, enabled);
    message.success(enabled ? '定时任务已启用' : '定时任务已停用');
    await refresh();
  };

  const runSchedule = async (item: UISchedule) => {
    const created = await runUIScheduleNow(item.id);
    setTask(created);
    message.success('定时任务已立即提交执行');
    await refresh();
  };

  const confirmArchiveSchedule = (item: UISchedule) => {
    Modal.confirm({
      title: `归档定时任务「${item.name}」？`,
      content: '归档后不再自动执行，历史任务和报告仍会保留。',
      okText: '归档',
      okButtonProps: { danger: true },
      cancelText: '取消',
      onOk: async () => {
        await archiveUISchedule(item.id);
        message.success('定时任务已归档');
        await refresh();
      },
    });
  };

  const columns = [
    {
      title: '场景',
      dataIndex: 'name',
      width: 220,
      render: (value: string, item: UIScenario) => (
        <Button className="ui-test-scenario-link" type="link" title={value} onClick={() => getScenario(item.id).then(setSelected)}>
          {value}
        </Button>
      ),
    },
    { title: 'URL', dataIndex: 'url', width: 240, ellipsis: { showTitle: false }, render: (value: string) => <Text ellipsis={{ tooltip: value }}>{value}</Text> },
    { title: '修订', dataIndex: 'revision', width: 72, render: (value: number) => `R${value}` },
    { title: '用例数', width: 88, render: (_: unknown, item: UIScenario) => item.cases?.filter((value) => value.scenario_revision === item.revision).length || 0 },
    { title: '状态', dataIndex: 'status', width: 120, render: statusTag },
    { title: '创建时间', dataIndex: 'created_at', width: 160, render: (value: string) => dayjs(value).format('YYYY-MM-DD HH:mm') },
    {
      title: '操作',
      width: 88,
      render: (_: unknown, item: UIScenario) => item.archived_at ? <Text type="secondary">历史</Text> : (
        <Button
          type="text"
          icon={<EditOutlined />}
          aria-label={`编辑场景 ${item.name}`}
          onClick={(event) => {
            event.stopPropagation();
            getScenario(item.id).then((detail) => {
              setSelected(detail);
              editForm.setFieldsValue({
                name: detail.name,
                url: detail.url,
                scenario_description: detail.scenario_description,
                recipients: detail.recipients.join(','),
                clear_credentials: false,
              });
              setEditOpen(true);
            });
          }}
        />
      ),
    },
  ];

  const scheduleColumns = [
    { title: '任务', dataIndex: 'name', ellipsis: true },
    { title: '场景', dataIndex: 'scenario_id', render: (value: number) => scenarios.find((item) => item.id === value)?.name || `#${value}` },
    { title: '执行间隔', dataIndex: 'interval_seconds', render: (value?: number) => value ? `${Math.round(value / 60)} 分钟` : '单次' },
    { title: '下次执行', dataIndex: 'next_run_at', render: (value?: string) => value ? dayjs(value).format('YYYY-MM-DD HH:mm') : '-' },
    { title: '最近结果', dataIndex: 'last_task', render: (value?: UISchedule['last_task']) => value ? <Space wrap>{statusTag(value.status)}<Button type="link" size="small" onClick={() => getExecutionTask(value.id).then(setTask)}>查看</Button></Space> : '-' },
    { title: '邮件', dataIndex: 'last_task', render: (value?: UISchedule['last_task']) => value?.notification_status || '-' },
    { title: '启用', dataIndex: 'enabled', render: (value: boolean, item: UISchedule) => <Switch checked={value} disabled={Boolean(item.archived_at)} onChange={(checked) => toggleSchedule(item, checked)} /> },
    {
      title: '操作',
      fixed: 'right' as const,
      width: 176,
      render: (_: unknown, item: UISchedule) => item.archived_at ? <Text type="secondary">已归档</Text> : (
        <Space size={4}>
          <Button type="text" icon={<PlayCircleOutlined />} aria-label={`立即执行 ${item.name}`} onClick={() => runSchedule(item)} />
          <Button type="text" icon={<EditOutlined />} aria-label={`编辑定时任务 ${item.name}`} onClick={() => openScheduleEdit(item)} />
          <Button danger type="text" icon={<DeleteOutlined />} aria-label={`归档定时任务 ${item.name}`} onClick={() => confirmArchiveSchedule(item)} />
        </Space>
      ),
    },
  ];

  const displayScheduleColumns = scheduleColumns.map((column, index) => index === 1 ? {
    title: '目标',
    render: (_: unknown, item: UISchedule) => item.script_version_id
      ? <Space size={6}><Tag color="blue">脚本</Tag><Text code>v{item.script_version_id}</Text></Space>
      : scenarios.find((scenario) => scenario.id === item.scenario_id)?.name || (item.scenario_id ? `#${item.scenario_id}` : '-'),
  } : column);

  return (
    <div className="ui-test-page">
      {canViewScripts && <ScriptAssetsPanel
        canCreateScenario={canCreateScenario}
        canImport={canImportScripts}
        canBuild={canBuildScripts}
        canApprove={canApproveScripts}
        canExecute={canExecuteScripts}
        canPublishMemory={canPublishMemory}
        canManageEnvironments={canManageEnvironments}
        scenarios={scenarios}
        schedules={schedules}
        onCreateProductionCase={() => openCreateScenario('workbench')}
        autoFocusScenarioId={autoFocusScenarioId}
        onAutoFocusConsumed={() => setAutoFocusScenarioId(undefined)}
        onManageScenarios={() => { setManagerSection('scenarios'); setManagerOpen(true); }}
        onManageSchedules={() => { setManagerSection('schedules'); setManagerOpen(true); }}
        onDataChanged={refresh}
      />}
      <Drawer
        title="UI 自动化资产管理"
        open={managerOpen}
        width={Math.min(1280, window.innerWidth * 0.96)}
        onClose={() => setManagerOpen(false)}
        destroyOnClose={false}
      >
      <PageHeader
        title="URL UI 测试"
        extra={<Space wrap><Checkbox checked={showArchived} onChange={(event) => setShowArchived(event.target.checked)}>显示归档</Checkbox><Button icon={<ReloadOutlined />} onClick={refresh}>刷新</Button><Button type="primary" icon={<PlusOutlined />} onClick={() => openCreateScenario('manager')}>新建场景</Button></Space>}
      />
      <Tabs activeKey={managerSection} onChange={(key) => setManagerSection(key as 'scenarios' | 'schedules')} className="ui-test-manager-tabs">
        <Tabs.TabPane tab="场景用例" key="scenarios">
      <div className="ui-test-grid">
        <Card title="场景列表" extra={loading ? <Spin size="small" /> : null}>
          <Table className="ui-test-scenario-table" rowKey="id" loading={loading} columns={columns} dataSource={scenarios} pagination={{ pageSize: 8 }} scroll={{ x: 988 }} tableLayout="fixed" onRow={(item) => ({ onClick: () => getScenario(item.id).then(setSelected) })} />
        </Card>
        <Card
          title={selected ? selected.name : '用例审批与执行'}
          extra={selected && !selected.archived_at ? <Space>
            <Button icon={<EditOutlined />} onClick={openScenarioEdit}>编辑</Button>
            <Button danger icon={<DeleteOutlined />} onClick={confirmArchiveScenario}>归档</Button>
          </Space> : null}
        >
          {!selected ? <Empty description="选择一个场景查看用例" /> : (
            <>
              <Descriptions size="small" column={1} bordered>
                <Descriptions.Item label="URL"><Text ellipsis={{ tooltip: selected.url }}>{selected.url}</Text></Descriptions.Item>
                <Descriptions.Item label="状态">{statusTag(selected.status)}</Descriptions.Item>
                <Descriptions.Item label="当前修订">R{selected.revision}</Descriptions.Item>
                <Descriptions.Item label="登录凭据">{selected.has_credentials ? '已配置' : '未配置'}</Descriptions.Item>
                {selected.archived_at && <Descriptions.Item label="归档时间">{dayjs(selected.archived_at).format('YYYY-MM-DD HH:mm')}</Descriptions.Item>}
                <Descriptions.Item label="描述"><Paragraph ellipsis={{ rows: 3, tooltip: selected.scenario_description }}>{selected.scenario_description}</Paragraph></Descriptions.Item>
              </Descriptions>
              <Divider />
              <List
                className="ui-test-case-list"
                dataSource={currentCases}
                locale={{ emptyText: selected.status === 'generating' ? '正在生成用例草稿...' : '暂无用例' }}
                renderItem={(item) => {
                  const version = item.versions[item.versions.length - 1];
                  const approved = item.approved_version_id === version?.id || version?.status === 'approved';
                  return <List.Item actions={[
                    version && !approved && !selected.archived_at ? <Button icon={<CheckCircleOutlined />} onClick={() => handleApprove(item, version)}>审批脚本</Button> : approved ? <Tag color="success">脚本已审批</Tag> : null,
                    version ? <Button icon={<CodeOutlined />} onClick={() => setSourceVersion(version)}>查看脚本</Button> : null,
                  ]}>
                    <List.Item.Meta title={<Space><Checkbox checked={selectedVersions.includes(version?.id || 0)} disabled={!approved || Boolean(selected.archived_at)} onChange={(event) => setSelectedVersions((values) => event.target.checked ? [...values, version.id] : values.filter((id) => id !== version.id))} />{item.title}</Space>} description={<Space>{statusTag(version?.status)}<Text type="secondary">{item.description}</Text></Space>} />
                  </List.Item>;
                }}
              />
              {historicalCases.length > 0 && <Collapse
                className="ui-test-history"
                items={[{
                  key: 'history',
                  label: `历史修订用例（${historicalCases.length}）`,
                  children: <List
                    size="small"
                    dataSource={historicalCases}
                    renderItem={(item) => {
                      const version = item.versions[item.versions.length - 1];
                      return <List.Item actions={version ? [<Button icon={<CodeOutlined />} onClick={() => setSourceVersion(version)}>查看脚本</Button>] : []}>
                        <List.Item.Meta
                          title={<Space><Tag>R{item.scenario_revision}</Tag>{item.title}</Space>}
                          description={<Space wrap>{statusTag(version?.status)}<Text type="secondary">仅保留历史，不可执行</Text></Space>}
                        />
                      </List.Item>;
                    }}
                  />,
                }]}
              />}
              <Space className="ui-test-actions" wrap>
                {!selected.archived_at && ['draft', 'generation_failed'].includes(selected.status) && <Button icon={<ReloadOutlined />} onClick={regenerateScenario}>生成当前修订用例</Button>}
                {pendingVersions.length > 0 && !selected.archived_at && <Button icon={<CheckCircleOutlined />} onClick={approveAllDrafts}>批量审批草稿</Button>}
                <Button icon={<ClockCircleOutlined />} disabled={!selectedVersions.length || Boolean(selected.archived_at)} onClick={() => {
                  setEditingSchedule(null);
                  scheduleForm.setFieldsValue({ name: `${selected?.name || ''} 定时回归`, interval_minutes: 1440, timezone: 'Asia/Shanghai', recipients: selected?.recipients.join(',') || '', enabled: true });
                  setScheduleOpen(true);
                }}>创建定时任务</Button>
                <Button type="primary" icon={<PlayCircleOutlined />} disabled={!selectedVersions.length || Boolean(selected.archived_at)} onClick={runTask}>执行选中用例</Button>
              </Space>
              {task && <Card size="small" className="ui-test-task-card" title={<Space>最近任务 {statusTag(task.status)}</Space>} extra={task.report_url && <Button icon={<FileSearchOutlined />} onClick={() => openProtectedArtifact(task.report_url)}>查看报告</Button>}>
                <Progress percent={task.aggregate.total ? Math.round(((task.aggregate.passed || 0) / task.aggregate.total) * 100) : task.status === 'running' ? 50 : 0} status={task.status === 'failed' || task.status === 'infrastructure_error' ? 'exception' : undefined} />
                <Text type="secondary">总用例 {task.aggregate.total || 0}，通过 {task.aggregate.passed || 0}，失败 {task.aggregate.failed || 0}，自愈 {task.case_runs.reduce((total, run) => total + ((run.result.healing as unknown[])?.length || 0), 0)}，通知 {task.notification_status}</Text>
                {task.case_runs.filter((run) => run.status === 'baseline_pending').map((run) => {
                  const item = cases.find((value) => value.versions.some((version) => version.id === run.case_version_id));
                  const version = item?.versions.find((value) => value.id === run.case_version_id);
                  const pending = version?.checkpoints.filter((checkpoint) => checkpoint.assertion_type === 'screenshot' && !version.baselines.some((baseline) => baseline.checkpoint_id === checkpoint.id && baseline.status === 'approved')) || [];
                  return pending.map((checkpoint) => {
                    const candidate = (run.result.checkpoints || []).find((value: Record<string, any>) => value.name === checkpoint.name);
                    return <Space key={`${run.id}-${checkpoint.id}`} className="ui-test-baseline-action" wrap>
                      <Button icon={<FileSearchOutlined />} onClick={() => openProtectedArtifact(candidate?.path)}>查看候选图</Button>
                      <Button type="primary" onClick={() => approveCandidate(run.id, checkpoint.id)}>批准「{item?.title}」截图基线</Button>
                    </Space>;
                  });
                })}
              </Card>}
            </>
          )}
        </Card>
      </div>
        </Tabs.TabPane>
        <Tabs.TabPane tab="定时任务" key="schedules">
      <Card className="ui-test-schedule-card" title="定时任务">
        <Table
          rowKey="id"
          columns={displayScheduleColumns}
          dataSource={schedules}
          pagination={{ pageSize: 6 }}
          scroll={{ x: 1080 }}
          locale={{ emptyText: '暂无定时任务' }}
        />
      </Card>
        </Tabs.TabPane>
      </Tabs>
      </Drawer>
      <Modal title={createEntry === 'workbench' ? '生产 UI 自动化用例' : '新建 UI 测试场景'} open={createOpen} onCancel={() => setCreateOpen(false)} onOk={() => form.submit()} confirmLoading={submitting} okText="生成用例草稿">
        <Form form={form} layout="vertical" onFinish={handleCreate} initialValues={{ recipients: '', generator: 'deepseek' }}>
          <Form.Item name="name" label="场景名称" rules={[{ required: true }]}><Input placeholder="例如：商城登录与下单" /></Form.Item>
          <Form.Item name="url" label="URL" rules={[{ required: true, type: 'url', message: '请输入完整的 http(s) URL' }]}><Input placeholder="http://localhost:3000" /></Form.Item>
          <Form.Item name="scenario_description" label="业务场景描述" rules={[{ required: true, min: 5 }]}><Input.TextArea rows={6} placeholder="例如：打开登录页，点击登录，输入用户名和密码，验证进入首页。每行或每句话可生成一个原子用例。" /></Form.Item>
          <Form.Item name="generator" label="用例生成方式"><Select options={[{ label: 'π Agent + DeepSeek + Playwright MCP', value: 'deepseek' }, { label: 'Codex + Playwright MCP 探索', value: 'codex' }, { label: '内置规则（无需模型）', value: 'builtin' }]} /></Form.Item>
          <Form.Item name="auth_username" label="登录账号" dependencies={['auth_password']} rules={[({ getFieldValue }) => ({
            validator(_, value) {
              return !getFieldValue('auth_password') || value ? Promise.resolve() : Promise.reject(new Error('请输入登录账号'));
            },
          })]}><Input autoComplete="username" /></Form.Item>
          <Form.Item name="auth_password" label="登录密码" dependencies={['auth_username']} rules={[({ getFieldValue }) => ({
            validator(_, value) {
              return !getFieldValue('auth_username') || value ? Promise.resolve() : Promise.reject(new Error('请输入登录密码'));
            },
          })]}><Input.Password autoComplete="new-password" /></Form.Item>
          <Form.Item name="recipients" label="任务完成通知邮箱"><Input placeholder="qa@example.com" /></Form.Item>
        </Form>
      </Modal>
      <Modal title="编辑 UI 测试场景" open={editOpen} onCancel={() => setEditOpen(false)} onOk={() => editForm.submit()} confirmLoading={submitting} okText="保存">
        <Form form={editForm} layout="vertical" onFinish={handleScenarioEdit}>
          <Form.Item name="name" label="场景名称" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="url" label="URL" rules={[{ required: true, type: 'url', message: '请输入完整的 http(s) URL' }]}><Input /></Form.Item>
          <Form.Item name="scenario_description" label="业务场景描述" rules={[{ required: true, min: 5 }]}><Input.TextArea rows={6} /></Form.Item>
          <Form.Item name="recipients" label="任务完成通知邮箱"><Input placeholder="qa@example.com" /></Form.Item>
          {selected?.has_credentials && <Form.Item name="clear_credentials" valuePropName="checked"><Checkbox>清除已保存的登录凭据</Checkbox></Form.Item>}
          <Form.Item noStyle shouldUpdate={(previous, current) => previous.clear_credentials !== current.clear_credentials}>
            {({ getFieldValue }) => {
              const clearing = Boolean(getFieldValue('clear_credentials'));
              return <>
                <Form.Item name="auth_username" label="替换登录账号" dependencies={['auth_password', 'clear_credentials']} rules={[({ getFieldValue: getValue }) => ({
                  validator(_, value) {
                    return clearing || !getValue('auth_password') || value ? Promise.resolve() : Promise.reject(new Error('请输入登录账号'));
                  },
                })]}><Input disabled={clearing} autoComplete="username" /></Form.Item>
                <Form.Item name="auth_password" label="替换登录密码" dependencies={['auth_username', 'clear_credentials']} rules={[({ getFieldValue: getValue }) => ({
                  validator(_, value) {
                    return clearing || !getValue('auth_username') || value ? Promise.resolve() : Promise.reject(new Error('请输入登录密码'));
                  },
                })]}><Input.Password disabled={clearing} autoComplete="new-password" /></Form.Item>
              </>;
            }}
          </Form.Item>
        </Form>
      </Modal>
      <Modal title="生成的测试草稿" open={Boolean(sourceVersion)} onCancel={() => setSourceVersion(null)} footer={null} width={900}>
        <Tabs items={[
          { key: 'source', label: 'Playwright Test', children: <pre className="ui-test-code">{sourceVersion?.source_code}</pre> },
          { key: 'manifest', label: 'Manifest', children: <pre className="ui-test-code">{JSON.stringify(sourceVersion?.manifest, null, 2)}</pre> },
        ]} />
      </Modal>
      <Modal title={editingSchedule ? '编辑定时 UI 测试任务' : '创建定时 UI 测试任务'} open={scheduleOpen} onCancel={() => { setScheduleOpen(false); setEditingSchedule(null); }} onOk={() => scheduleForm.submit()} okText={editingSchedule ? '保存' : '创建任务'}>
        <Form form={scheduleForm} layout="vertical" onFinish={saveSchedule}>
          <Form.Item name="name" label="任务名称" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="interval_minutes" label="执行间隔（分钟）" rules={[{ required: true }]}><InputNumber min={5} max={525600} step={5} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="timezone" label="时区" rules={[{ required: true }]}><Select options={[{ label: 'Asia/Shanghai', value: 'Asia/Shanghai' }, { label: 'UTC', value: 'UTC' }]} /></Form.Item>
          <Form.Item name="recipients" label="任务完成通知邮箱"><Input placeholder="qa@example.com" /></Form.Item>
          {editingSchedule && <Form.Item name="enabled" label="启用" valuePropName="checked"><Switch /></Form.Item>}
        </Form>
      </Modal>
    </div>
  );
}
