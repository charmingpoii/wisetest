import { useState, useEffect, useCallback } from 'react';
import {
  Table, Button, Upload, message, Tag, Modal, Spin,
  Input, Radio, Form, TreeSelect, Select, Progress,
  Space,
} from 'antd';
import {
  UploadOutlined, DeleteOutlined, ReloadOutlined, DownloadOutlined,
  EyeOutlined, PlusOutlined, SafetyCertificateOutlined,
  LoadingOutlined, FileSearchOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { useAuthStore } from '@/stores/authStore';
import {
  createOutlineAgentic, startAgenticGeneration, getGenerationRun, cancelGenerationRun,
  getOutlines, deleteOutline,
  previewOutline, downloadOutline,
} from '@/api/testcase';
import type { GenerationRun, SkillBinding, SkillBindingScope } from '@/api/testcase';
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

  const { hasPermission } = useAuthStore();
  const createDirty = createModalVisible && Boolean(
    title.trim() || supplement.trim() || file || inputMode !== 'mixed' || selectedCategoryIds.length
    || selectedSkillIds.length || selectedRuleTemplateId !== defaultTemplateId
  );
  useUnsavedChanges(createDirty || (regenerateModalVisible && regenerateDirty));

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
    const hasGenerating = outlines.some((o) => o.status === 'generating');
    if (!hasGenerating) return;

    const timer = setInterval(() => {
      fetchOutlines();
    }, 2000);

    return () => clearInterval(timer);
  }, [outlines, fetchOutlines]);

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
      const createRes = await createOutlineAgentic({
        title: title.trim(),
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

      const genRes = await startAgenticGeneration(outlineId, {
        ruleTemplateId: selectedRuleTemplateId,
        skillIds: selectedSkillIds.length > 0 ? selectedSkillIds : undefined,
        skillBindings: selectedSkillIds.map((id) => selectedSkillBindings[id] || { skill_id: id, scope: 'global', scene_indices: [] }),
      });

      setAgentRunId(genRes?.run_id || null);
      setAgentRun(null);
      if (genRes?.run_id) setAgentModalVisible(true);

      message.success('已提交 Agent 生成任务');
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
    setRegenerateDirty(false);
    setRegeneratingId(record.id);
    setRegenerateTemplateId(record.rule_template_id || defaultTemplateId);
    setRegenerateSkillIds(record.skill_ids || []);
    setRegenerateScenes(record.scenes || []);
    const existingBindings = (record.skill_bindings || (record.skill_ids || []).map((id: number) => ({ skill_id: id, scope: 'global', scene_indices: [] }))) as SkillBinding[];
    setRegenerateSkillBindings(Object.fromEntries(existingBindings.map((binding) => [binding.skill_id, binding])));
    setRegenerateModalVisible(true);
  };

  const handleRegenerateConfirm = async () => {
    if (!regeneratingId) return;
    setRegenerating(true);
    try {
      const genRes = await startAgenticGeneration(regeneratingId, {
        ruleTemplateId: regenerateTemplateId,
        skillIds: regenerateSkillIds.length > 0 ? regenerateSkillIds : undefined,
        skillBindings: regenerateSkillIds.map((id) => regenerateSkillBindings[id] || { skill_id: id, scope: 'global', scene_indices: [] }),
      });

      setAgentRunId(genRes?.run_id || null);
      setAgentRun(null);
      if (genRes?.run_id) setAgentModalVisible(true);

      message.success('已提交 Agent 重新生成任务');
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
      render: (t: string) => <StatusTag status={t} mapping={outlineStatusMap} />,
    },
    {
      title: '进度',
      key: 'progress',
      width: 160,
      render: (_: any, record: any) => {
        const total = record.total_scenes ?? 0;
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
          hasPermission('testcase:create') && {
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
      生成测试用例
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
        title="生成测试用例"
        open={createModalVisible}
        onCancel={requestCloseCreateModal}
        onOk={handleCreate}
        confirmLoading={creating}
        okText="创建并生成"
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
            <Form.Item label="规则模板" extra="默认使用个人默认模板；未设置时使用系统默认规则。">
              <Select placeholder="选择规则模板（可选）" value={selectedRuleTemplateId} onChange={(val) => setSelectedRuleTemplateId(val)} allowClear loading={ruleTemplates.length === 0} options={ruleTemplates.map((t) => ({ label: `${t.name} ${t.visibility === 'system' ? '[系统]' : t.visibility === 'public' ? '[公开]' : '[私有]'}`, value: t.id }))} />
            </Form.Item>
            <Form.Item label="测试技能" extra="专项技能会在基础规则之上叠加对应场景的生成策略。">
              <Select mode="multiple" placeholder="选择测试技能（可多选）" value={selectedSkillIds} onChange={(val) => {
                const ids = val as number[];
                setSelectedSkillIds(ids);
                setSelectedSkillBindings((current) => Object.fromEntries(ids.map((id) => [id, current[id] || { skill_id: id, scope: skills.find((skill) => skill.id === id)?.category === 'general' ? 'global' : 'auto', scene_indices: [] }])));
              }} allowClear loading={skills.length === 0} options={skills.map((s) => ({ label: `${s.name} [${s.category}] ${s.visibility === 'system' ? '[系统]' : s.visibility === 'public' ? '[公开]' : '[私有]'}`, value: s.id }))} />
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
            <h3>大纲内容</h3>
            {(inputMode === 'file_only' || inputMode === 'mixed') && (
              <Form.Item label="上传大纲文件" required>
                <Upload beforeUpload={() => false} onChange={(info: any) => { const nextFile = info.file?.originFileObj || info.file; if (nextFile && nextFile instanceof File) setFile(nextFile); }} onRemove={() => setFile(null)} maxCount={1} accept=".xmind,.md,.xlsx,.xls">
                  <Button icon={<UploadOutlined />}>{file ? file.name : '选择文件'}</Button>
                </Upload>
              </Form.Item>
            )}
            {(inputMode === 'text_only' || inputMode === 'mixed') && (
              <Form.Item label={inputMode === 'text_only' ? '测试大纲文字' : '补充文字'} required extra="可指定用例总数，例如：本次共生成 20 条用例。">
                <Input.TextArea placeholder={inputMode === 'text_only' ? '输入测试大纲内容，系统将提取场景并生成用例。' : '补充测试要求、关注重点或特殊场景说明。'} value={supplement} onChange={(e) => setSupplement(e.target.value)} rows={6} maxLength={5000} showCount />
              </Form.Item>
            )}
          </section>
        </Form>
      </Modal>

      {/* 重新生成 Modal */}
      <Modal
        title="重新生成测试用例"
        open={regenerateModalVisible}
        onCancel={requestCloseRegenerateModal}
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
              options={skills.map((s) => ({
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
