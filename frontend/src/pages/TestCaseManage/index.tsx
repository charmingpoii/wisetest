import { useState, useEffect, useCallback } from 'react';
import {
  Table, Button, Upload, message, Tag, Modal, Spin,
  Input, Radio, Form, TreeSelect, Select, Progress,
  Space, Alert, InputNumber,
} from 'antd';
import {
  UploadOutlined, DeleteOutlined, ReloadOutlined, DownloadOutlined, MinusCircleOutlined,
  EyeOutlined, PlusOutlined, SafetyCertificateOutlined,
  LoadingOutlined, FileSearchOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { useNavigate } from 'react-router-dom';
import GenerationModelSelect from '@/components/GenerationModelSelect';
import { useAuthStore } from '@/stores/authStore';
import {
  createOutlineAgentic, startAgenticGeneration, getGenerationRun, cancelGenerationRun,
  getOutlines, getOutlineDetail, deleteOutline, confirmOutlineDraft, retryOutlineDraft,
  previewOutline, downloadOutline,
} from '@/api/testcase';
import type { ConfirmedOutlineScene, CountOverride, GenerationRun, SkillBinding, SkillBindingScope } from '@/api/testcase';
import { getCategoryTree } from '@/api/document';
import { getRuleTemplates, getMyDefaultTemplate } from '@/api/ruleTemplate';
import { getSkills } from '@/api/skill';
import TestCaseReviewDrawer from '@/pages/TestCaseReview';
import PageHeader from '@/components/PageHeader';
import DataTable from '@/components/DataTable';
import ActionButtonGroup from '@/components/ActionButtonGroup';
import AgentGenerationProgress from '@/components/AgentGenerationProgress';
import ContentPanel from '@/components/ContentPanel';
import PageToolbar from '@/components/PageToolbar';
import { confirmDiscardChanges, useUnsavedChanges } from '@/components/Workspace/context';
import StatusTag from '@/components/StatusTag';
import { canAccessGeneratedCases } from '@/utils/testcaseGenerationStatus';
import './index.css';

const outlineStatusMap: Record<string, { text: string; color: string }> = {
  pending: { text: '等待中', color: 'default' },
  outline_generating: { text: '大纲生成中', color: 'processing' },
  outline_draft: { text: '大纲待确认', color: 'warning' },
  outline_failed: { text: '大纲生成失败', color: 'error' },
  generating: { text: '生成中', color: 'processing' },
  completed: { text: '已完成', color: 'success' },
  partial_failed: { text: '部分完成', color: 'warning' },
  cancelled: { text: '已终止', color: 'default' },
  failed: { text: '失败', color: 'error' },
};

type InputMode = 'file_only' | 'text_only' | 'mixed';

const convertCategoryToTreeNode = (cat: any): any => ({
  title: cat.name,
  value: cat.id,
  key: String(cat.id),
  children: (cat.children || []).map((child: any) => convertCategoryToTreeNode(child)),
});

export default function TestCaseManage() {
  const navigate = useNavigate();
  const [modelId, setModelId] = useState<number | null>(null);
  const [regenerateModelId, setRegenerateModelId] = useState<number | null>(null);
  const [outlines, setOutlines] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [draft, setDraft] = useState<{ id: number; revision: number; scenes: ConfirmedOutlineScene[] } | null>(null);
  const [draftModelId, setDraftModelId] = useState<number | null>(null);
  const [retryId, setRetryId] = useState<number | null>(null);
  const [draftBusy, setDraftBusy] = useState(false);
  const [draftGenerationId, setDraftGenerationId] = useState<number | null>(null);
  const [countOverrideMode, setCountOverrideMode] = useState<'inherit' | 'adaptive' | 'fixed_total'>('inherit');
  const [caseCountTarget, setCaseCountTarget] = useState(20);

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
  const [skills, setSkills] = useState<any[]>([]);
  const [selectedSkillIds, setSelectedSkillIds] = useState<number[]>([]);
  const [selectedSkillBindings, setSelectedSkillBindings] = useState<Record<number, SkillBinding>>({});
  const [form] = Form.useForm();

  // 重新生成 Modal 状态
  const [regenerateModalVisible, setRegenerateModalVisible] = useState(false);
  const [regeneratingId, setRegeneratingId] = useState<number | null>(null);
  const [regenerateTemplateId, setRegenerateTemplateId] = useState<number | null>(null);
  const [regenerateSkillIds, setRegenerateSkillIds] = useState<number[]>([]);
  const [regenerateSkillBindings, setRegenerateSkillBindings] = useState<Record<number, SkillBinding>>({});
  const [regenerateScenes, setRegenerateScenes] = useState<any[]>([]);
  const [regenerating, setRegenerating] = useState(false);
  const [regenerateDirty, setRegenerateDirty] = useState(false);

  const [reviewDrawerVisible, setReviewDrawerVisible] = useState(false);
  const [reviewOutlineId, setReviewOutlineId] = useState<number | null>(null);
  const [reviewOutlineTitle, setReviewOutlineTitle] = useState('');

  // Agent 生成进度弹窗状态
  const [agentModalVisible, setAgentModalVisible] = useState(false);
  const [agentRunId, setAgentRunId] = useState<number | null>(null);
  const [agentRun, setAgentRun] = useState<GenerationRun | null>(null);

  const { hasPermission, user } = useAuthStore();
  const functionalSkills = skills.filter((skill) => skill.category !== 'api');
  const createDirty = createModalVisible && Boolean(
    title.trim() || supplement.trim() || file || inputMode !== 'mixed' || selectedCategoryIds.length
    || selectedSkillIds.length || selectedRuleTemplateId !== defaultTemplateId
  );
  useUnsavedChanges(createDirty || Boolean(draft) || (regenerateModalVisible && regenerateDirty));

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

  // 当存在生成中的大纲时，每 2 秒轮询一次进度
  useEffect(() => {
    const hasGenerating = outlines.some((o) => ['generating', 'outline_generating'].includes(o.status));
    if (!hasGenerating) return;

    const timer = setInterval(() => {
      fetchOutlines();
    }, 2000);

    return () => clearInterval(timer);
  }, [outlines, fetchOutlines]);

  useEffect(() => {
    if (!draftGenerationId) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      try {
        const detail = await getOutlineDetail(draftGenerationId);
        if (stopped) return;
        setOutlines((items) => items.map((item) => item.id === detail.id ? detail : item));
        if (detail.status === 'outline_draft') {
          openDraft(detail);
          setDraftGenerationId(null);
          return;
        }
        if (detail.status === 'outline_failed') {
          setRetryId(detail.id);
          setDraftGenerationId(null);
          message.error(detail.error_message || '大纲生成失败，可在列表重试');
          return;
        }
      } catch {
        // The outline list polling also reports task completion.
      }
      if (!stopped) timer = setTimeout(poll, 1500);
    };
    void poll();
    return () => { stopped = true; if (timer) clearTimeout(timer); };
  }, [draftGenerationId]);

  // Agent 进度弹窗轮询
  useEffect(() => {
    if (!agentModalVisible || !agentRunId) return;

    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      try {
        const data = await getGenerationRun(agentRunId);
        if (!data || stopped) return;
        setAgentRun(data);
        if (['completed', 'partial_failed', 'failed', 'cancelled'].includes(data.status)) {
          fetchOutlines();
          return;
        }
      } catch (e) {
        console.error('获取 Agent 进度失败', e);
      }
      if (!stopped) timer = setTimeout(poll, 2000);
    };

    void poll();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
  }, [agentModalVisible, agentRunId, fetchOutlines]);

  const handleCancelGeneration = useCallback(async () => {
    if (!agentRunId) return;
    try {
      await cancelGenerationRun(agentRunId);
      const cancelledRun = await getGenerationRun(agentRunId);
      setAgentRun(cancelledRun);
      await fetchOutlines();
      message.success('已终止测试用例生成');
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '终止生成失败');
      throw e;
    }
  }, [agentRunId, fetchOutlines]);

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

  // 加载测试技能列表
  const loadSkills = useCallback(async () => {
    try {
      const res = await getSkills({ scope: 'all', include_inactive: false, limit: 100 });
      setSkills(res.items || []);
    } catch (e) {
      console.error('加载测试技能失败', e);
    }
  }, []);

  useEffect(() => {
    if (createModalVisible) {
      loadRuleTemplates();
      loadSkills();
    }
  }, [createModalVisible, loadRuleTemplates, loadSkills]);

  useEffect(() => {
    if (regenerateModalVisible) {
      loadRuleTemplates();
      loadSkills();
    }
  }, [regenerateModalVisible, loadRuleTemplates, loadSkills]);

  const resetCreateForm = () => {
    setTitle('');
    setSupplement('');
    setFile(null);
    setInputMode('mixed');
    setSelectedCategoryIds([]);
    setSelectedRuleTemplateId(defaultTemplateId);
    setSelectedSkillIds([]);
    setSelectedSkillBindings({});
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
      message.warning('请输入需求描述');
      return;
    }
    if (inputMode === 'mixed' && !file) {
      message.warning('请上传文件');
      return;
    }
    setCreating(true);
    try {
      const createRes = await createOutlineAgentic({
        title: title.trim(),
        draftFirst: true,
        modelConnectionId: modelId,
        file: inputMode === 'text_only' ? null : file,
        supplement: inputMode === 'file_only' ? undefined : supplement.trim(),
        categoryIds: selectedCategoryIds.length > 0 ? selectedCategoryIds : undefined,
        ruleTemplateId: selectedRuleTemplateId,
        skillIds: selectedSkillIds.length > 0 ? selectedSkillIds : undefined,
        skillBindings: selectedSkillIds.map((id) => selectedSkillBindings[id] || { skill_id: id, scope: 'global', scene_indices: [] }),
      });
      const outlineId = createRes?.id;
      if (!outlineId) {
        throw new Error('创建大纲后未返回 outline_id');
      }

      setDraftGenerationId(outlineId);
      setCreateModalVisible(false);
      message.success('已提交大纲生成，完成后可编辑并确认');
      fetchOutlines();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '创建失败');
    } finally {
      setCreating(false);
    }
  };

  const openDraft = (record: any) => setDraft({
    id: record.id, revision: record.outline_revision,
    scenes: (record.scenes || []).map((scene: ConfirmedOutlineScene) => ({ ...scene })),
  });

  const updateDraftScene = (index: number, change: Partial<ConfirmedOutlineScene>) => {
    setDraft((current) => current && ({ ...current, scenes: current.scenes.map((scene, i) => i === index ? { ...scene, ...change } : scene) }));
  };

  const saveDraft = async () => {
    if (!draft) return;
    if (!draft.scenes.length || draft.scenes.some((scene) => !scene.scene.trim())) {
      message.warning('请保留至少一个测试点并填写每个测试点的描述');
      return;
    }
    setDraftBusy(true);
    try {
      await confirmOutlineDraft(draft.id, draft.revision, draft.scenes);
      setDraft(null);
      resetCreateForm();
      message.success('大纲已确认，可以生成用例');
      await fetchOutlines();
    } catch {
      // API client displays validation or stale revision errors.
    } finally {
      setDraftBusy(false);
    }
  };

  const retryDraft = async () => {
    if (retryId == null) return;
    setDraftBusy(true);
    try {
      await retryOutlineDraft(retryId, draftModelId);
      setRetryId(null);
      setDraftGenerationId(retryId);
      await fetchOutlines();
    } catch {
      // API client displays errors.
    } finally {
      setDraftBusy(false);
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
    setRegenerateDirty(false);
    setCountOverrideMode('inherit');
    setCaseCountTarget(Math.max(record.scenes?.length || 1, 20));
    setRegenerateModelId(null);
    setRegeneratingId(record.id);
    setRegenerateTemplateId(record.rule_template_id || defaultTemplateId);
    setRegenerateSkillIds((record.skill_ids || []).filter((id: number) => !skills.some((skill) => skill.id === id && skill.category === 'api')));
    setRegenerateScenes(record.scenes || []);
    const existingBindings = (record.skill_bindings || (record.skill_ids || []).map((id: number) => ({ skill_id: id, scope: 'global', scene_indices: [] }))) as SkillBinding[];
    setRegenerateSkillBindings(Object.fromEntries(existingBindings.map((binding) => [binding.skill_id, binding])));
    setRegenerateModalVisible(true);
  };

  const handleRegenerateConfirm = async () => {
    if (!regeneratingId) return;
    if (countOverrideMode === 'fixed_total' && (caseCountTarget < Math.max(1, regenerateScenes.length) || caseCountTarget > 5000)) {
      message.warning(`本次总数须在 ${Math.max(1, regenerateScenes.length)} 到 5000 之间`);
      return;
    }
    setRegenerating(true);
    try {
      const countOverride: CountOverride | undefined = countOverrideMode === 'adaptive'
        ? { mode: 'adaptive' }
        : countOverrideMode === 'fixed_total' ? { mode: 'fixed_total', total: caseCountTarget } : undefined;
      const genRes = await startAgenticGeneration(regeneratingId, {
        modelConnectionId: regenerateModelId,
        ruleTemplateId: regenerateTemplateId,
        countOverride,
        skillIds: regenerateSkillIds.length > 0 ? regenerateSkillIds : undefined,
        skillBindings: regenerateSkillIds.map((id) => regenerateSkillBindings[id] || { skill_id: id, scope: 'global', scene_indices: [] }),
      });

      setAgentRunId(genRes?.run_id || null);
      setAgentRun(null);
      if (genRes?.run_id) setAgentModalVisible(true);

      message.success('已提交用例生成任务');
      setRegenerateModalVisible(false);
      setRegeneratingId(null);
      setRegenerateDirty(false);
      fetchOutlines();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '重新生成失败');
    } finally {
      setRegenerating(false);
    }
  };

  const openCreateModal = () => {
    resetCreateForm();
    setModelId(null);
    setCreateModalVisible(true);
  };

  const requestCloseCreateModal = async () => {
    if (createDirty && !(await confirmDiscardChanges('当前测试用例生成配置将被清空。'))) return;
    setCreateModalVisible(false);
    resetCreateForm();
  };

  const requestCloseRegenerateModal = async () => {
    if (regenerateDirty && !(await confirmDiscardChanges('当前重新生成配置将被清空。'))) return;
    setRegenerateModalVisible(false);
    setRegeneratingId(null);
    setRegenerateDirty(false);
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
    if (!canAccessGeneratedCases(record.status)) {
      message.warning('生成结果尚不可用，请稍后再试');
      return;
    }
    setPreviewTitle(`${record.title} - 预览`);
    setPreviewVisible(true);
    setPreviewOutlineId(record.id);
    setPreviewColumns([]);
    await fetchPreviewPage(record.id, 1, 10);
  };

  const handleOpenReview = (record: any) => {
    if (!canAccessGeneratedCases(record.status)) {
      message.warning('生成结果尚不可用，无法审批');
      return;
    }
    setReviewOutlineId(record.id);
    setReviewOutlineTitle(record.title);
    setReviewDrawerVisible(true);
  };

  const handleViewProgress = (record: any) => {
    if (!record.latest_run_id) {
      message.warning('暂无生成记录');
      return;
    }
    setAgentRunId(record.latest_run_id);
    setAgentRun(null);
    setAgentModalVisible(true);
  };

  const columns = [
    { title: '标题', dataIndex: 'title', key: 'title', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (t: string, record: any) => t === 'pending' && record.outline_confirmed_at ? <Tag color="blue">待生成用例</Tag> : <StatusTag status={t} mapping={outlineStatusMap} />,
    },
    {
      title: '进度',
      key: 'progress',
      width: 160,
      render: (_: any, record: any) => {
        const total = record.total_scenes ?? 0;
        if (record.status.startsWith('outline_')) return record.status === 'outline_draft' ? `${total} 个待确认测试点` : record.error_message || '—';
        if (record.status === 'pending' && record.outline_confirmed_at) return `${total} 个已确认测试点`;
        const isCompleted = record.status === 'completed';
        // 完成后用真实覆盖（有用例的测试点数 covered_scenes）；生成中用已处理测试点展示进度
        const covered = isCompleted
          ? (record.covered_scenes ?? 0)
          : (record.processed_scenes ?? 0);
        const percent = total ? Math.min(100, Math.round((covered / total) * 100)) : 0;
        const label = isCompleted ? '测试点覆盖率' : '生成进度';
        const uncovered = isCompleted ? Math.max(0, total - covered) : 0;
        return (
          <div style={{ minWidth: 120 }}>
            <div style={{ fontSize: 12, color: 'rgba(0,0,0,0.65)', marginBottom: 2 }}>
              {label} {percent}%
              <span style={{ color: uncovered > 0 ? '#fa8c16' : 'rgba(0,0,0,0.45)' }}>
                （{covered}/{total} 测试点）
              </span>
            </div>
            <Progress
              percent={percent}
              size="small"
              showInfo={false}
              status={record.status === 'failed' ? 'exception' : 'active'}
            />
            <div style={{ fontSize: 12, color: 'rgba(0,0,0,0.45)', marginTop: 2 }}>
              共生成 {record.generated_count ?? 0} 条测试用例
              {uncovered > 0 ? `，${uncovered} 个测试点未覆盖` : ''}
            </div>
          </div>
        );
      },
    },
    {
      title: '生成结果',
      key: 'result',
      width: 120,
      render: (_: any, record: any) =>
        record.has_result_file ? (
          <Tag color="blue">Excel 已生成</Tag>
        ) : (
          <Tag>未生成</Tag>
        ),
    },
    {
      title: 'LLM 用量',
      key: 'llm_usage',
      width: 130,
      render: (_: any, record: any) => {
        const tokens = record.llm_tokens ?? 0;
        const costUsd = record.llm_cost_usd ?? 0;
        // 粗略按 1 USD = 7.2 CNY 折算，仅作成本感知
        const costYuan = (costUsd / 1_000_000 * 7.2).toFixed(4);
        return (
          <div style={{ fontSize: 12 }}>
            <div>{tokens.toLocaleString()} tokens</div>
            {costUsd > 0 && (
              <div style={{ color: 'rgba(0,0,0,0.45)' }}>≈ ¥{costYuan}</div>
            )}
          </div>
        );
      },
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
      width: 200,
      render: (_: any, record: any) => {
        const canGenerate = hasPermission('testcase:create') && (record.outline_revision == null || user?.is_superuser || user?.id === record.created_by);
        if (record.status.startsWith('outline_') || (record.status === 'pending' && record.outline_confirmed_at)) {
          const action = record.status === 'outline_draft'
            ? { key: 'confirm-outline', label: '编辑并确认大纲', onClick: () => openDraft(record) }
            : record.status === 'outline_failed'
              ? { key: 'retry-outline', label: '重试大纲', onClick: () => { setDraftModelId(null); setRetryId(record.id); } }
              : record.status === 'pending'
                ? { key: 'start-cases', label: '生成用例', onClick: () => handleRegenerate(record) }
                : null;
          return <ActionButtonGroup actions={canGenerate && action ? [action] : []} moreActions={canGenerate && hasPermission('testcase:delete') && record.status !== 'outline_generating' ? [{ key: 'delete', label: '删除', danger: true, onClick: () => Modal.confirm({ title: '删除此大纲？', onOk: () => handleDelete(record.id) }) }] : []} />;
        }
        const actions = [
          {
            key: 'view-progress',
            icon: record.status === 'generating' ? <LoadingOutlined /> : <FileSearchOutlined />,
            label: ['completed', 'partial_failed', 'failed'].includes(record.status) ? '查看结果' : '查看进度',
            onClick: () => handleViewProgress(record),
            disabled: !record.latest_run_id,
          },
          {
            key: 'preview',
            icon: <EyeOutlined />,
            label: '预览',
            onClick: () => handlePreview(record),
            disabled: !canAccessGeneratedCases(record.status),
          },
          {
            key: 'download',
            icon: <DownloadOutlined />,
            label: '下载',
            onClick: () => handleDownload(record),
            disabled: !canAccessGeneratedCases(record.status),
          },
          {
            key: 'review',
            icon: <SafetyCertificateOutlined />,
            label: '审批',
            onClick: () => handleOpenReview(record),
            disabled: !canAccessGeneratedCases(record.status),
          },
        ];
        const moreActions = [
          canGenerate && record.status !== 'generating' && {
            key: 'regenerate',
            icon: <ReloadOutlined />,
            label: '重新生成',
            onClick: () => handleRegenerate(record),
          },
          hasPermission('testcase:delete') && {
            key: 'delete',
            icon: <DeleteOutlined />,
            label: '删除',
            danger: true,
            confirmTitle: '确认删除?',
            confirmDescription: `确定删除大纲 "${record.title}" 吗？`,
            onClick: () => handleDelete(record.id),
          },
        ].filter(Boolean) as any;

        return <ActionButtonGroup actions={actions} moreActions={moreActions} />;
      },
    },
  ];

  const createButton = hasPermission('testcase:create') ? (
    <Button type="primary" icon={<PlusOutlined />} onClick={openCreateModal}>
      AI 生成测试大纲
    </Button>
  ) : null;

  return (
    <div className="testcase-page">
      <PageHeader
        title="测试用例生成"
        subtitle="管理测试大纲、生成进度与评审结果"
      />
      <PageToolbar
        meta={`共 ${outlines.length} 个生成任务`}
        actions={
          <Space size={8}>
            <Button icon={<ReloadOutlined />} loading={loading} onClick={() => fetchOutlines()}>
              刷新
            </Button>
            {hasPermission('testcase:create') && <Button onClick={() => navigate('/settings/models')}>生成模型</Button>}
            {createButton}
          </Space>
        }
      />
      <ContentPanel className="testcase-table-panel" flush>
        <DataTable
          rowKey="id"
          columns={columns}
          dataSource={outlines}
          loading={loading}
          pagination={{ pageSize: 10 }}
          emptyTitle="暂无生成任务"
          emptyDescription="创建任务后，可在这里跟踪生成、下载和评审状态。"
          emptyAction={createButton}
        />
      </ContentPanel>

      {/* 新建大纲 Modal */}
      <Modal
        title="从需求生成测试大纲"
        open={createModalVisible}
        onCancel={requestCloseCreateModal}
        onOk={handleCreate}
        confirmLoading={creating}
        okText="生成大纲"
        cancelText="取消"
        width={720}
      >
        <Form layout="vertical" form={form}>
          <section className="testcase-form-section">
            <h3>任务信息</h3>
            <Form.Item label="标题 / 名称" required>
              <Input placeholder="例如：登录模块测试用例" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={100} showCount />
            </Form.Item>
            <Form.Item label="输入模式" required>
              <Radio.Group value={inputMode} onChange={(e) => setInputMode(e.target.value)} optionType="button" buttonStyle="solid">
                <Radio.Button value="file_only">仅文件</Radio.Button>
                <Radio.Button value="text_only">仅文字</Radio.Button>
                <Radio.Button value="mixed">文件 + 补充</Radio.Button>
              </Radio.Group>
            </Form.Item>
          </section>

          <section className="testcase-form-section">
            <h3>生成策略</h3>
            <Form.Item label="关联知识库分类" extra="选择后，系统会检索相关业务文档作为生成参考。">
              <TreeSelect treeData={categoryTreeData} value={selectedCategoryIds} onChange={(value) => setSelectedCategoryIds(value as number[])} treeCheckable showCheckedStrategy={TreeSelect.SHOW_PARENT} placeholder="选择业务模块分类" style={{ width: '100%' }} allowClear maxTagCount={3} />
            </Form.Item>
            <Form.Item label="生成模型"><GenerationModelSelect value={modelId} onChange={setModelId} /></Form.Item>
            <Form.Item label="规则模板" extra="默认使用个人默认模板；未设置时使用系统默认规则。">
              <Select placeholder="选择规则模板（可选）" value={selectedRuleTemplateId} onChange={(val) => setSelectedRuleTemplateId(val)} allowClear loading={ruleTemplates.length === 0} options={ruleTemplates.map((t) => ({ label: `${t.name} ${t.visibility === 'system' ? '[系统]' : t.visibility === 'public' ? '[公开]' : '[私有]'}`, value: t.id }))} />
            </Form.Item>
            <Form.Item label="测试技能" extra="专项技能会在基础规则之上叠加对应场景的生成策略。">
              <Select mode="multiple" placeholder="选择测试技能（可多选）" value={selectedSkillIds} onChange={(val) => {
                const ids = val as number[];
                setSelectedSkillIds(ids);
                setSelectedSkillBindings((current) => Object.fromEntries(ids.map((id) => [id, current[id] || { skill_id: id, scope: skills.find((skill) => skill.id === id)?.category === 'general' ? 'global' : 'auto', scene_indices: [] }])));
              }} allowClear options={functionalSkills.map((s) => ({ label: s.name, value: s.id }))} />
            </Form.Item>
            {selectedSkillIds.map((id) => (
              <Form.Item key={id} label={skills.find((skill) => skill.id === id)?.name || `Skill ${id}`}>
                <Radio.Group
                  optionType="button"
                  value={(selectedSkillBindings[id]?.scope || 'global') as SkillBindingScope}
                  onChange={(event) => setSelectedSkillBindings((current) => ({ ...current, [id]: { skill_id: id, scope: event.target.value, scene_indices: [] } }))}
                  options={[{ label: '全部测试点', value: 'global' }, { label: '自动匹配', value: 'auto' }, { label: '手动指定', value: 'manual', disabled: true }]}
                />
              </Form.Item>
            ))}
          </section>

          <section className="testcase-form-section">
            <h3>需求材料</h3>
            {(inputMode === 'file_only' || inputMode === 'mixed') && (
              <Form.Item label="上传需求文件" required>
                <Upload beforeUpload={() => false} onChange={(info: any) => { const nextFile = info.file?.originFileObj || info.file; if (nextFile && nextFile instanceof File) setFile(nextFile); }} onRemove={() => setFile(null)} maxCount={1} accept=".docx,.pdf,.txt,.xmind,.md,.xlsx,.xls">
                  <Button icon={<UploadOutlined />}>{file ? file.name : '选择文件'}</Button>
                </Upload>
              </Form.Item>
            )}
            {(inputMode === 'text_only' || inputMode === 'mixed') && (
              <Form.Item label={inputMode === 'text_only' ? '需求描述' : '补充需求'} required={inputMode === 'text_only'}>
                <Input.TextArea placeholder="描述业务流程、规则和预期行为" value={supplement} onChange={(e) => setSupplement(e.target.value)} rows={6} maxLength={5000} showCount />
              </Form.Item>
            )}
          </section>
        </Form>
      </Modal>

      <Modal title="编辑并确认测试大纲" open={Boolean(draft)} width={820} okText="确认大纲" cancelText="稍后确认" confirmLoading={draftBusy}
        onOk={() => void saveDraft()} onCancel={() => { if (!draftBusy) setDraft(null); }}>
        <Alert type="info" showIcon message="确认后可基于这些测试点生成用例。" />
        <div className="testcase-outline-scenes">
          {draft?.scenes.map((scene, index) => (
            <div className="testcase-form-section" key={index}>
              <Space><strong>测试点 {index + 1}</strong><Button type="text" danger icon={<MinusCircleOutlined />} aria-label={`删除测试点 ${index + 1}`} onClick={() => setDraft((current) => current && ({ ...current, scenes: current.scenes.filter((_, i) => i !== index) }))} /></Space>
              <Form layout="vertical">
                <Form.Item label="模块"><Input aria-label={`模块 ${index + 1}`} value={scene.module || ''} maxLength={2000} onChange={(e) => updateDraftScene(index, { module: e.target.value })} /></Form.Item>
                <Form.Item label="测试点" required><Input.TextArea aria-label={`测试点 ${index + 1}`} value={scene.scene} maxLength={2000} onChange={(e) => updateDraftScene(index, { scene: e.target.value })} autoSize={{ minRows: 2, maxRows: 4 }} /></Form.Item>
                <Form.Item label="需求依据"><Input.TextArea aria-label={`需求依据 ${index + 1}`} value={scene.requirement || ''} maxLength={2000} onChange={(e) => updateDraftScene(index, { requirement: e.target.value })} autoSize /></Form.Item>
              </Form>
            </div>
          ))}
        </div>
        <Button icon={<PlusOutlined />} disabled={(draft?.scenes.length || 0) >= 200} onClick={() => setDraft((current) => current && ({ ...current, scenes: [...current.scenes, { scene: '' }] }))}>添加测试点</Button>
      </Modal>

      <Modal title="重试大纲生成" open={retryId != null} okText="重试" cancelText="取消" confirmLoading={draftBusy}
        onOk={() => void retryDraft()} onCancel={() => { if (!draftBusy) setRetryId(null); }}>
        <Form layout="vertical"><Form.Item label="生成模型"><GenerationModelSelect value={draftModelId} onChange={setDraftModelId} /></Form.Item></Form>
      </Modal>

      {/* 重新生成 Modal */}
      <Modal
        title="生成测试用例"
        open={regenerateModalVisible}
        onCancel={requestCloseRegenerateModal}
        onOk={handleRegenerateConfirm}
        confirmLoading={regenerating}
        okText="生成用例"
        cancelText="取消"
        width={480}
      >
        <Form layout="vertical">
          <Form.Item label="生成模型"><GenerationModelSelect value={regenerateModelId} onChange={(id) => { setRegenerateModelId(id); setRegenerateDirty(true); }} /></Form.Item>
          <Form.Item label="用例数量" extra="默认按需求覆盖生成，固定总数低于需要的覆盖量时会明确提示缺口。">
            <Select value={countOverrideMode} options={[{ value: 'inherit', label: '沿用规则模板' }, { value: 'adaptive', label: '按覆盖自适应' }, { value: 'fixed_total', label: '指定本次总数' }]} onChange={(value) => { setCountOverrideMode(value); setRegenerateDirty(true); }} />
          </Form.Item>
          {countOverrideMode === 'fixed_total' && <Form.Item label="本次总数"><InputNumber min={Math.max(regenerateScenes.length, 1)} max={5000} precision={0} value={caseCountTarget} onChange={(value) => { if (value != null) setCaseCountTarget(value); }} /></Form.Item>}
          <Form.Item label="规则模板（可选）">
            <Select
              placeholder="选择规则模板，留空则沿用原模板"
              value={regenerateTemplateId}
              onChange={(val) => {
                setRegenerateTemplateId(val);
                setRegenerateDirty(true);
              }}
              allowClear
              options={ruleTemplates.map((t) => ({
                label: `${t.name} ${t.visibility === 'system' ? '[系统]' : t.visibility === 'public' ? '[公开]' : '[私有]'}`,
                value: t.id,
              }))}
            />
          </Form.Item>

          <Form.Item label="测试技能（可选）">
            <Select
              mode="multiple"
              placeholder="选择测试技能，留空则沿用原技能"
              value={regenerateSkillIds}
              onChange={(val) => {
                const ids = val as number[];
                setRegenerateSkillIds(ids);
                setRegenerateSkillBindings((current) => Object.fromEntries(ids.map((id) => [id, current[id] || { skill_id: id, scope: 'global', scene_indices: [] }])));
                setRegenerateDirty(true);
              }}
              allowClear
              loading={skills.length === 0}
              options={functionalSkills.map((s) => ({
                label: `${s.name} [${s.category}] ${s.visibility === 'system' ? '[系统]' : s.visibility === 'public' ? '[公开]' : '[私有]'}`,
                value: s.id,
              }))}
            />
          </Form.Item>
          {regenerateSkillIds.map((id) => {
            const binding = regenerateSkillBindings[id] || { skill_id: id, scope: 'global' as const, scene_indices: [] };
            return (
              <Form.Item key={id} label={skills.find((skill) => skill.id === id)?.name || `Skill ${id}`}>
                <Space direction="vertical" style={{ width: '100%' }}>
                  <Radio.Group optionType="button" value={binding.scope} onChange={(event) => {
                    setRegenerateSkillBindings((current) => ({ ...current, [id]: { skill_id: id, scope: event.target.value, scene_indices: [] } }));
                    setRegenerateDirty(true);
                  }} options={[{ label: '全部测试点', value: 'global' }, { label: '自动匹配', value: 'auto' }, { label: '手动指定', value: 'manual', disabled: regenerateScenes.length === 0 }]} />
                  {binding.scope === 'manual' && (
                    <Select mode="multiple" value={binding.scene_indices} onChange={(indices) => setRegenerateSkillBindings((current) => ({ ...current, [id]: { ...binding, scene_indices: indices } }))} options={regenerateScenes.map((scene, index) => ({ value: index, label: `${index + 1}. ${scene.scene || scene}` }))} />
                  )}
                </Space>
              </Form.Item>
            );
          })}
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
      <TestCaseReviewDrawer
        outlineId={reviewOutlineId}
        outlineTitle={reviewOutlineTitle}
        visible={reviewDrawerVisible}
        onClose={() => {
          setReviewDrawerVisible(false);
          setReviewOutlineId(null);
          void fetchOutlines();
        }}
        onFinished={() => {
          fetchOutlines();
        }}
      />

      <AgentGenerationProgress
        open={agentModalVisible}
        run={agentRun}
        onClose={() => setAgentModalVisible(false)}
        onCancelGeneration={handleCancelGeneration}
      />
    </div>
  );
}
