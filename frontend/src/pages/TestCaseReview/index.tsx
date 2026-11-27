import GenerationModelSelect from '@/components/GenerationModelSelect';
import { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import {
  Drawer, Button, Table, Tag, Space, Select, message,
  Typography, Popconfirm, Collapse, Tree, Checkbox, Modal, Input, Tooltip,
} from 'antd';
import type { TableRowSelection } from 'antd/es/table/interface';
import type { DataNode } from 'antd/es/tree';
import {
  CloseOutlined, CheckCircleOutlined, CloseCircleOutlined,
  ExclamationCircleOutlined, ReloadOutlined, UndoOutlined,
  MenuUnfoldOutlined, LeftOutlined, RightOutlined, AimOutlined,
} from '@ant-design/icons';
import {
  getOutlineScenes, getOutlineTestCases, matchTestCase,
  approveTestCase, batchApproveTestCases, finishOutlineReview,
  regenerateTestCase, regenerateScene,
} from '@/api/testcase';
import { confirmDiscardChanges, useUnsavedChanges } from '@/components/Workspace/context';
import ActionButtonGroup from '@/components/ActionButtonGroup';
import './index.css';

const { Title, Text } = Typography;

interface Scene {
  index: number;
  scene: string;
  requirement?: string;
  iteration_version?: string;
  case_count?: number;
  approved_count?: number;
  rejected_count?: number;
}

interface TestCaseItem {
  id: number;
  title: string;
  requirement?: string;
  module?: string;
  priority?: string;
  expected_result?: string;
  scene_index?: number | null;
  match_status?: string;
  matched_by?: string;
  approval_status?: string;
  created_at?: string;
}

interface TestCaseReviewDrawerProps {
  outlineId: number | null;
  outlineTitle?: string;
  visible: boolean;
  onClose: () => void;
  onFinished?: () => void;
}

const approvalStatusMap: Record<string, { text: string; color: string }> = {
  pending: { text: '待审批', color: 'default' },
  approved: { text: '已通过', color: 'success' },
  rejected: { text: '已驳回', color: 'error' },
};

export default function TestCaseReviewDrawer({
  outlineId,
  outlineTitle = '',
  visible,
  onClose,
  onFinished,
}: TestCaseReviewDrawerProps) {
  const [scenes, setScenes] = useState<Scene[]>([]);
  const [cases, setCases] = useState<TestCaseItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [activeKeys, setActiveKeys] = useState<string[]>([]);
  const [expandedTreeKeys, setExpandedTreeKeys] = useState<string[]>([]);
  const [selectedTreeKeys, setSelectedTreeKeys] = useState<string[]>([]);
  const [mobileTreeOpen, setMobileTreeOpen] = useState(false);
  const [currentUncoveredSceneIndex, setCurrentUncoveredSceneIndex] = useState<number | null>(null);
  const [allScenesModalOpen, setAllScenesModalOpen] = useState(false);
  const [loadingSceneIndexes, setLoadingSceneIndexes] = useState<number[]>([]);
  const loadedSceneIndexes = useRef(new Set<number>());

  // 重新生成指令弹窗（单条用例 / 单测试点共用）
  const [regenTarget, setRegenTarget] = useState<
    { type: 'case'; id: number; title: string } | { type: 'scene'; sceneIndex: number; scene: string } | null
  >(null);
  const [regenModelId, setRegenModelId] = useState<number | null>(null);
  const [regenInstruction, setRegenInstruction] = useState('');
  const [regenLoading, setRegenLoading] = useState(false);
  const regenDirty = visible && regenTarget != null && Boolean(regenInstruction.trim());
  useUnsavedChanges(regenDirty);

  const requestCloseRegenerate = async () => {
    if (regenDirty && !(await confirmDiscardChanges('当前重新生成指令将被清空。'))) return;
    setRegenTarget(null);
    setRegenInstruction('');
  };

  const requestCloseDrawer = async () => {
    if (regenDirty && !(await confirmDiscardChanges('当前重新生成指令将被清空。'))) return;
    setRegenTarget(null);
    setRegenInstruction('');
    onClose();
  };

  const fetchSceneSummary = useCallback(async () => {
    if (!outlineId) return [];
    const response = await getOutlineScenes(outlineId);
    const loadedScenes: Scene[] = (Array.isArray(response) ? response : response?.data) || [];
    setScenes(loadedScenes);
    return loadedScenes;
  }, [outlineId]);

  const fetchData = useCallback(async () => {
    if (!outlineId) return;
    setLoading(true);
    try {
      await fetchSceneSummary();
      setCases([]);
      loadedSceneIndexes.current.clear();
      setSelectedRowKeys([]);
      setActiveKeys([]);
      setExpandedTreeKeys([]);
      setSelectedTreeKeys([]);
      setMobileTreeOpen(false);
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '加载审批数据失败');
    } finally {
      setLoading(false);
    }
  }, [outlineId, fetchSceneSummary]);

  const loadSceneCases = useCallback(async (sceneIndex: number, force = false) => {
    if (!outlineId || (!force && loadedSceneIndexes.current.has(sceneIndex))) return;
    setLoadingSceneIndexes((prev) => [...prev, sceneIndex]);
    try {
      const response = await getOutlineTestCases(outlineId, {
        scene_index: sceneIndex,
        limit: 500,
      });
      const items: TestCaseItem[] = response.items || [];
      setCases((prev) => [
        ...prev.filter((item) => item.scene_index !== sceneIndex),
        ...items,
      ]);
      loadedSceneIndexes.current.add(sceneIndex);
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '加载测试点用例失败');
    } finally {
      setLoadingSceneIndexes((prev) => prev.filter((index) => index !== sceneIndex));
    }
  }, [outlineId]);

  useEffect(() => {
    if (visible && outlineId) {
      fetchData();
      setSelectedRowKeys([]);
    }
  }, [visible, outlineId, fetchData]);

  const grouped = useMemo(() => {
    const map: Record<number, TestCaseItem[]> = {};
    const unmatched: TestCaseItem[] = [];
    const validIndexes = new Set(scenes.map((s) => s.index));
    cases.forEach((c) => {
      const idx = c.scene_index;
      if (idx != null && validIndexes.has(idx)) {
        map[idx] = [...(map[idx] || []), c];
      } else {
        unmatched.push(c);
      }
    });
    return { map, unmatched };
  }, [cases, scenes]);

  const sceneStats = useMemo(() => {
    const stats: Record<number, { total: number; approved: number; rejected: number }> = {};
    scenes.forEach((scene) => {
      stats[scene.index] = {
        total: scene.case_count || 0,
        approved: scene.approved_count || 0,
        rejected: scene.rejected_count || 0,
      };
    });
    return stats;
  }, [scenes]);

  const requirementGroups = useMemo(() => {
    const groups = new Map<string, Scene[]>();
    scenes.forEach((s) => {
      const req = s.requirement?.trim() || '未分组';
      if (!groups.has(req)) groups.set(req, []);
      groups.get(req)!.push(s);
    });
    return Array.from(groups.entries()).map(([requirement, items], reqIndex) => ({
      requirement,
      reqIndex,
      scenes: items,
    }));
  }, [scenes]);

  const reqStats = useMemo(() => {
    const stats: Record<string, { total: number; approved: number; rejected: number }> = {};
    requirementGroups.forEach(({ requirement, scenes: groupScenes }) => {
      const sum = { total: 0, approved: 0, rejected: 0 };
      groupScenes.forEach((s) => {
        const st = sceneStats[s.index] || { total: 0, approved: 0, rejected: 0 };
        sum.total += st.total;
        sum.approved += st.approved;
        sum.rejected += st.rejected;
      });
      stats[requirement] = sum;
    });
    return stats;
  }, [requirementGroups, sceneStats]);

  const uncoveredScenes = useMemo(
    () => scenes.filter((s) => !(sceneStats[s.index]?.total > 0)),
    [scenes, sceneStats]
  );

  const focusScene = useCallback((
    sceneIndex: number,
    options: { ensurePanelOpen?: boolean; scroll?: boolean; closeTree?: boolean } = {},
  ) => {
    const { ensurePanelOpen = true, scroll = true, closeTree = true } = options;
    const panelKey = String(sceneIndex);

    if (ensurePanelOpen) {
      setActiveKeys((prev) => (prev.includes(panelKey) ? prev : [...prev, panelKey]));
    }
    void loadSceneCases(sceneIndex);
    setSelectedTreeKeys([`scene-${sceneIndex}`]);
    setExpandedTreeKeys((prev) => {
      const scene = scenes.find((item) => item.index === sceneIndex);
      const requirement = scene?.requirement?.trim() || '未分组';
      const requirementKey = `req-${requirement}`;
      return prev.includes(requirementKey) ? prev : [...prev, requirementKey];
    });
    if (closeTree) setMobileTreeOpen(false);

    if (scroll) {
      setTimeout(() => {
        document
          .getElementById(`scene-header-${sceneIndex}`)
          ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }, 50);
    }
  }, [loadSceneCases, scenes]);

  const handleJumpToScene = useCallback((sceneIndex: number) => {
    setCurrentUncoveredSceneIndex(sceneIndex);
    focusScene(sceneIndex);
  }, [focusScene]);

  useEffect(() => {
    if (uncoveredScenes.length === 0) {
      setCurrentUncoveredSceneIndex(null);
      return;
    }

    if (currentUncoveredSceneIndex == null) {
      setCurrentUncoveredSceneIndex(uncoveredScenes[0].index);
      return;
    }

    if (!uncoveredScenes.some((scene) => scene.index === currentUncoveredSceneIndex)) {
      const nextScene = uncoveredScenes.find((scene) => scene.index > currentUncoveredSceneIndex)
        || uncoveredScenes[0];
      setCurrentUncoveredSceneIndex(nextScene.index);
      focusScene(nextScene.index);
    }
  }, [currentUncoveredSceneIndex, focusScene, uncoveredScenes]);

  const handleMatch = useCallback(async (caseId: number, sceneIndex: number) => {
    try {
      // 拦截器已解包，res 即用例对象本身（含新的 scene_index/match_status/matched_by）
      const updated = await matchTestCase(caseId, sceneIndex);
      setCases((prev) =>
        prev.map((c) => (c.id === caseId ? { ...c, ...updated } : c))
      );
      // 确保目标分组面板展开，避免用例“移动后看不到”（additive，不收起其它面板）
      const targetKey = sceneIndex === -1 ? 'unmatched' : String(sceneIndex);
      setActiveKeys((prev) => (prev.includes(targetKey) ? prev : [...prev, targetKey]));
      await fetchSceneSummary();
      message.success('匹配已更新');
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '匹配失败');
    }
  }, [fetchSceneSummary]);

  const handleApprove = useCallback(async (caseId: number, status: 'approved' | 'rejected') => {
    try {
      await approveTestCase(caseId, status);
      setCases((prev) =>
        prev.map((c) => (c.id === caseId ? { ...c, approval_status: status } : c))
      );
      await fetchSceneSummary();
      message.success('审批已更新');
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '审批失败');
    }
  }, [fetchSceneSummary]);

  const openRegenCase = (record: TestCaseItem) => {
    setRegenTarget({ type: 'case', id: record.id, title: record.title });
    setRegenInstruction('');
  };

  const openRegenScene = (s: Scene) => {
    setRegenTarget({ type: 'scene', sceneIndex: s.index, scene: s.scene });
    setRegenInstruction('');
  };

  const handleRegenConfirm = async () => {
    if (!regenTarget) return;
    setRegenLoading(true);
    try {
      if (regenTarget.type === 'case') {
        await regenerateTestCase(regenTarget.id, regenInstruction, regenModelId);
        message.success('用例已重新生成');
      } else if (outlineId != null) {
        const res = await regenerateScene(outlineId, regenTarget.sceneIndex, regenInstruction, regenModelId);
        message.success(res?.data?.message || res?.message || '测试点已重新生成');
      }
      setRegenTarget(null);
      setRegenInstruction('');
      await fetchData();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '重新生成失败');
    } finally {
      setRegenLoading(false);
    }
  };

  const handleBatchApprove = async (status: 'approved' | 'rejected') => {
    if (selectedRowKeys.length === 0) {
      message.warning('请先选择用例');
      return;
    }
    if (!outlineId) return;
    setSubmitting(true);
    try {
      await batchApproveTestCases(outlineId, selectedRowKeys as number[], status);
      setCases((prev) =>
        prev.map((c) => (selectedRowKeys.includes(c.id) ? { ...c, approval_status: status } : c))
      );
      setSelectedRowKeys([]);
      await fetchSceneSummary();
      message.success('批量审批成功');
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '批量审批失败');
    } finally {
      setSubmitting(false);
    }
  };

  const handleBatchMatch = async (sceneIndex: number) => {
    if (selectedRowKeys.length === 0) {
      message.warning('请先选择用例');
      return;
    }
    try {
      const results = await Promise.all(
        selectedRowKeys.map((id) => matchTestCase(id as number, sceneIndex))
      );
      const updatedMap = new Map<number, any>();
      selectedRowKeys.forEach((id, idx) => {
        // 拦截器已解包，results[idx] 即用例对象本身
        const updated = results[idx];
        if (updated) {
          updatedMap.set(id as number, updated);
        }
      });
      setCases((prev) =>
        prev.map((c) => {
          const updated = updatedMap.get(c.id);
          return updated ? { ...c, ...updated } : c;
        })
      );
      // 确保目标分组面板展开
      const targetKey = sceneIndex === -1 ? 'unmatched' : String(sceneIndex);
      setActiveKeys((prev) => (prev.includes(targetKey) ? prev : [...prev, targetKey]));
      setSelectedRowKeys([]);
      await fetchSceneSummary();
      message.success('批量匹配成功');
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '批量匹配失败');
    }
  };

  const handleFinish = async (status: 'approved' | 'rejected') => {
    if (!outlineId) return;
    setSubmitting(true);
    try {
      await finishOutlineReview(outlineId, status);
      message.success('大纲审批完成');
      onFinished?.();
      onClose();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '完成审批失败');
    } finally {
      setSubmitting(false);
    }
  };

  const sceneOptions = useMemo(() => {
    return scenes.map((s) => ({ label: `[${s.index}] ${s.scene.slice(0, 40)}`, value: s.index }));
  }, [scenes]);

  const columns = useMemo(
    () => [
      {
        title: '标题',
        dataIndex: 'title',
        key: 'title',
        width: 200,
        ellipsis: true,
      },
      {
        title: '优先级',
        dataIndex: 'priority',
        key: 'priority',
        width: 80,
      },
      {
        title: '预期结果',
        dataIndex: 'expected_result',
        key: 'expected_result',
        ellipsis: true,
      },
      {
        title: '对应测试点',
        key: 'scene_index',
        width: 220,
        render: (_: any, record: TestCaseItem) => (
          <Select
            style={{ width: 200 }}
            value={record.scene_index ?? -1}
            onChange={(val) => handleMatch(record.id, val as number)}
            options={[{ label: '未匹配', value: -1 }, ...sceneOptions]}
            size="small"
          />
        ),
      },
      {
        title: '匹配方式',
        dataIndex: 'matched_by',
        key: 'matched_by',
        width: 90,
        render: (v: string) => (
          <Tag color={v === 'ai' ? 'processing' : 'warning'}>{v === 'ai' ? 'AI' : '人工'}</Tag>
        ),
      },
      {
        title: '审批状态',
        dataIndex: 'approval_status',
        key: 'approval_status',
        width: 100,
        render: (v: string) => {
          const map = approvalStatusMap[v] || { text: v, color: 'default' };
          return <Tag color={map.color}>{map.text}</Tag>;
        },
      },
      {
        title: '操作',
        key: 'action',
        width: 170,
        render: (_: any, record: TestCaseItem) => (
          <ActionButtonGroup
            actions={
              record.approval_status === 'rejected'
                ? [
                    {
                      key: 'restore',
                      icon: <UndoOutlined />,
                      label: '恢复',
                      onClick: () => handleApprove(record.id, 'approved'),
                    },
                    {
                      key: 'regenerate',
                      icon: <ReloadOutlined />,
                      label: '重新生成',
                      onClick: () => openRegenCase(record),
                    },
                  ]
                : [
                    {
                      key: 'reject',
                      icon: <CloseOutlined />,
                      label: '驳回',
                      danger: true,
                      onClick: () => handleApprove(record.id, 'rejected'),
                      confirmTitle: '确认驳回此用例？',
                    },
                    {
                      key: 'regenerate',
                      icon: <ReloadOutlined />,
                      label: '重新生成',
                      onClick: () => openRegenCase(record),
                    },
                  ]
            }
          />
        ),
      },
    ],
    [handleApprove, handleMatch, sceneOptions]
  );

  const groupRowSelection = (groupCases: TestCaseItem[]): TableRowSelection<TestCaseItem> => {
    const groupIds = groupCases.map((c) => c.id);
    const selectedInGroup = selectedRowKeys.filter((k) => groupIds.includes(k as number));
    const allSelected = groupCases.length > 0 && selectedInGroup.length === groupCases.length;
    const someSelected = selectedInGroup.length > 0 && !allSelected;

    return {
      selectedRowKeys: selectedInGroup,
      onChange: (keys: React.Key[]) => {
        setSelectedRowKeys((prev) => [
          ...prev.filter((k) => !groupIds.includes(k as number)),
          ...(keys as number[]),
        ]);
      },
      getCheckboxProps: () => ({
        indeterminate: someSelected,
      }),
    };
  };

  const toggleSelectGroup = (groupCases: TestCaseItem[], checked: boolean) => {
    const groupIds = groupCases.map((c) => c.id);
    if (checked) {
      setSelectedRowKeys((prev) => Array.from(new Set([...prev, ...groupIds])));
    } else {
      setSelectedRowKeys((prev) => prev.filter((k) => !groupIds.includes(k as number)));
    }
  };

  const handleCollapseChange = (keys: string | string[]) => {
    const nextKeys = (Array.isArray(keys) ? keys : [keys]).map(String);
    const openedSceneKey = nextKeys.find((key) => (
      key !== 'unmatched'
      && /^\d+$/.test(key)
      && !activeKeys.includes(key)
    ));
    setActiveKeys(nextKeys);
    if (openedSceneKey != null) {
      focusScene(Number(openedSceneKey), { ensurePanelOpen: false });
    }
  };

  const handleTreeSelect = (selectedKeys: React.Key[]) => {
    const key = String(selectedKeys[0] || '');
    if (!key) return;

    if (key.startsWith('scene-')) {
      const idx = Number(key.replace('scene-', ''));
      focusScene(idx);
    } else if (key.startsWith('req-')) {
      const req = key.replace('req-', '');
      const reqSceneIndexes = requirementGroups
        .find((g) => g.requirement === req)
        ?.scenes.map((s) => s.index) || [];
      if (reqSceneIndexes.length > 0) {
        focusScene(reqSceneIndexes[0]);
      }
    }
  };

  const renderStatsTags = (stats: { total: number; approved: number; rejected: number }, uncovered: boolean) => {
    if (uncovered) {
      return (
        <Tag icon={<ExclamationCircleOutlined />} color="error">
          未覆盖
        </Tag>
      );
    }
    return (
      <Space size={4}>
        <Tag>共 {stats.total}</Tag>
        <Tag color="success">通过 {stats.approved}</Tag>
        <Tag color="error">驳回 {stats.rejected}</Tag>
      </Space>
    );
  };

  const treeData: DataNode[] = useMemo(() => {
    return requirementGroups.map(({ requirement, scenes: groupScenes }) => {
      const stats = reqStats[requirement] || { total: 0, approved: 0, rejected: 0 };
      const uncovered = stats.total === 0;
      return {
        title: (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Text strong>{requirement}</Text>
            {renderStatsTags(stats, uncovered)}
          </div>
        ),
        key: `req-${requirement}`,
        children: groupScenes.map((s) => {
          const st = sceneStats[s.index] || { total: 0, approved: 0, rejected: 0 };
          const sceneUncovered = st.total === 0;
          return {
            title: (
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <Text>[{s.index}] {s.scene.length > 6 ? s.scene.slice(0, 6) + '...' : s.scene}</Text>
                {renderStatsTags(st, sceneUncovered)}
              </div>
            ),
            key: `scene-${s.index}`,
          };
        }),
      };
    });
  }, [requirementGroups, reqStats, sceneStats]);

  const renderScenePanelHeader = (s: Scene, groupCases: TestCaseItem[]) => {
    const stats = sceneStats[s.index] || { total: 0, approved: 0, rejected: 0 };
    const uncovered = stats.total === 0;
    const groupIds = groupCases.map((c) => c.id);
    const selectedInGroup = selectedRowKeys.filter((k) => groupIds.includes(k as number));
    const allSelected = groupCases.length > 0 && selectedInGroup.length === groupCases.length;

    return (
      <div
        id={`scene-header-${s.index}`}
        style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap', width: '100%' }}
      >
        <Checkbox
          checked={allSelected}
          indeterminate={selectedInGroup.length > 0 && !allSelected}
          onChange={(e) => toggleSelectGroup(groupCases, e.target.checked)}
          onClick={(e) => e.stopPropagation()}
        />
        <Text strong>[{s.index}]</Text>
        <Text>{s.scene}</Text>
        {s.requirement && <Tag>{s.requirement}</Tag>}
        {uncovered ? (
          <Tag icon={<ExclamationCircleOutlined />} color="error">
            未覆盖
          </Tag>
        ) : (
          <Space size="small">
            <Tag>共 {stats.total}</Tag>
            <Tag color="success">通过 {stats.approved}</Tag>
            <Tag color="error">驳回 {stats.rejected}</Tag>
          </Space>
        )}
        <Button
          size="small"
          icon={<ReloadOutlined />}
          style={{ marginLeft: 'auto' }}
          onClick={(e) => {
            e.stopPropagation();
            openRegenScene(s);
          }}
        >
          重新生成
        </Button>
      </div>
    );
  };

  const renderUnmatchedPanelHeader = (groupCases: TestCaseItem[]) => {
    const stats = sceneStats[-1] || { total: grouped.unmatched.length, approved: 0, rejected: 0 };
    const groupIds = groupCases.map((c) => c.id);
    const selectedInGroup = selectedRowKeys.filter((k) => groupIds.includes(k as number));
    const allSelected = groupCases.length > 0 && selectedInGroup.length === groupCases.length;

    return (
      <div
        id="scene-header-unmatched"
        style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap', width: '100%' }}
      >
        <Checkbox
          checked={allSelected}
          indeterminate={selectedInGroup.length > 0 && !allSelected}
          onChange={(e) => toggleSelectGroup(groupCases, e.target.checked)}
          onClick={(e) => e.stopPropagation()}
        />
        <Text strong>未匹配用例</Text>
        <Space size="small">
          <Tag>共 {stats.total}</Tag>
          <Tag color="success">通过 {stats.approved}</Tag>
          <Tag color="error">驳回 {stats.rejected}</Tag>
        </Space>
      </div>
    );
  };

  const currentUncoveredPosition = uncoveredScenes.findIndex(
    (scene) => scene.index === currentUncoveredSceneIndex
  );
  const canApproveOutline = uncoveredScenes.length === 0;

  return (
    <Drawer
      rootClassName="testcase-review-drawer"
      title={
        <div className="testcase-review-drawer-title">
          <Title level={5} style={{ margin: 0 }}>测试用例审批</Title>
          {outlineTitle && <Text type="secondary">{outlineTitle}</Text>}
        </div>
      }
      placement="right"
      width="90%"
      onClose={requestCloseDrawer}
      open={visible}
      footer={
        <Space wrap>
          <Button onClick={requestCloseDrawer}>关闭</Button>
          {!canApproveOutline && (
            <Tag color="warning">仍有 {uncoveredScenes.length} 个测试点未覆盖</Tag>
          )}
          <Popconfirm
            title="确认完成审批？"
            description={canApproveOutline
              ? '完成后将更新大纲审批状态'
              : `仍有 ${uncoveredScenes.length} 个测试点未覆盖，不能通过审批`}
            onConfirm={() => handleFinish('approved')}
            disabled={!canApproveOutline}
          >
            <Button
              type="primary"
              icon={<CheckCircleOutlined />}
              loading={submitting}
              disabled={!canApproveOutline}
            >
              通过并关闭
            </Button>
          </Popconfirm>
          <Popconfirm
            title="确认驳回整个大纲？"
            onConfirm={() => handleFinish('rejected')}
          >
            <Button danger icon={<CloseCircleOutlined />} loading={submitting}>
              驳回并关闭
            </Button>
          </Popconfirm>
        </Space>
      }
    >
      <div className="testcase-review-workspace">
        <button
          type="button"
          className={`testcase-review-tree-mask${mobileTreeOpen ? ' is-open' : ''}`}
          aria-label="关闭测试点树"
          onClick={() => setMobileTreeOpen(false)}
        />

        <aside className={`testcase-review-sidebar${mobileTreeOpen ? ' is-open' : ''}`}>
          <div className="testcase-review-sidebar-header">
            <Title level={5} style={{ margin: 0 }}>大纲测试点</Title>
            <Space size={4}>
              <Button size="small" onClick={() => setAllScenesModalOpen(true)}>
                查看全部
              </Button>
              <Tooltip title="关闭测试点树">
                <Button
                  className="testcase-review-mobile-close"
                  type="text"
                  size="small"
                  aria-label="关闭测试点树"
                  icon={<CloseOutlined />}
                  onClick={() => setMobileTreeOpen(false)}
                />
              </Tooltip>
            </Space>
          </div>
          <div className="testcase-review-sidebar-summary">
            <Text type="secondary">
              共 {scenes.reduce((total, scene) => total + (scene.case_count || 0), 0)} 条用例，展开测试点加载详情
            </Text>
          </div>
          <div className="testcase-review-tree-scroll">
            <Tree
              treeData={treeData}
              expandedKeys={expandedTreeKeys}
              selectedKeys={selectedTreeKeys}
              onExpand={(keys) => setExpandedTreeKeys(keys as string[])}
              onSelect={handleTreeSelect}
              selectable
              showLine
            />
          </div>
        </aside>

        <main className="testcase-review-main">
          <div className="testcase-review-toolbar">
            <div className="testcase-review-toolbar-heading">
              <Button
                className="testcase-review-tree-trigger"
                icon={<MenuUnfoldOutlined />}
                onClick={() => setMobileTreeOpen(true)}
              >
                测试点树
              </Button>
              <Title level={5}>按测试点分组查看</Title>
            </div>

            {uncoveredScenes.length > 0 && (
              <div className="testcase-review-uncovered-nav" aria-label="遗漏测试点导航">
                <Tag icon={<ExclamationCircleOutlined />} color="warning">
                  遗漏 {uncoveredScenes.length}
                </Tag>
                <Select
                  aria-label="当前遗漏测试点"
                  className="testcase-review-uncovered-select"
                  size="small"
                  value={currentUncoveredSceneIndex ?? undefined}
                  onChange={handleJumpToScene}
                  options={uncoveredScenes.map((scene) => ({
                    value: scene.index,
                    label: `[${scene.index}] ${scene.scene}`,
                  }))}
                />
                <Tooltip title="定位当前遗漏测试点">
                  <Button
                    size="small"
                    aria-label="定位当前遗漏测试点"
                    icon={<AimOutlined />}
                    disabled={currentUncoveredSceneIndex == null}
                    onClick={() => {
                      if (currentUncoveredSceneIndex != null) {
                        handleJumpToScene(currentUncoveredSceneIndex);
                      }
                    }}
                  />
                </Tooltip>
                <Tooltip title="上一个遗漏测试点">
                  <Button
                    size="small"
                    aria-label="上一个遗漏测试点"
                    icon={<LeftOutlined />}
                    disabled={currentUncoveredPosition <= 0}
                    onClick={() => handleJumpToScene(uncoveredScenes[currentUncoveredPosition - 1].index)}
                  />
                </Tooltip>
                <Tooltip title="下一个遗漏测试点">
                  <Button
                    size="small"
                    aria-label="下一个遗漏测试点"
                    icon={<RightOutlined />}
                    disabled={
                      currentUncoveredPosition < 0
                      || currentUncoveredPosition >= uncoveredScenes.length - 1
                    }
                    onClick={() => handleJumpToScene(uncoveredScenes[currentUncoveredPosition + 1].index)}
                  />
                </Tooltip>
              </div>
            )}

            {selectedRowKeys.length > 0 && (
              <div className="testcase-review-batch-toolbar">
                <Text strong>已选择 {selectedRowKeys.length} 条用例</Text>
                <Popconfirm
                  title="确认批量驳回？"
                  onConfirm={() => handleBatchApprove('rejected')}
                >
                  <Button size="small" danger icon={<CloseOutlined />} loading={submitting}>
                    批量驳回
                  </Button>
                </Popconfirm>
                <Popconfirm
                  title="确认批量恢复为已通过？"
                  onConfirm={() => handleBatchApprove('approved')}
                >
                  <Button size="small" icon={<UndoOutlined />} loading={submitting}>
                    批量恢复
                  </Button>
                </Popconfirm>
                <Select
                  size="small"
                  placeholder="批量匹配到测试点"
                  style={{ width: 180 }}
                  onChange={(val) => handleBatchMatch(val as number)}
                  options={[{ label: '未匹配', value: -1 }, ...sceneOptions]}
                  allowClear
                />
                <Button size="small" onClick={() => setSelectedRowKeys([])}>
                  清空选择
                </Button>
              </div>
            )}
          </div>

          <div className="testcase-review-case-scroll">
            <Collapse
              activeKey={activeKeys}
              onChange={handleCollapseChange}
              destroyOnHidden
              items={[
                ...scenes.map((s) => {
                  const groupCases = grouped.map[s.index] || [];
                  return {
                    key: String(s.index),
                    label: renderScenePanelHeader(s, groupCases),
                    children: (
                      <Table
                        rowKey="id"
                        columns={columns}
                        dataSource={groupCases}
                        loading={loadingSceneIndexes.includes(s.index)}
                        pagination={false}
                        rowSelection={groupRowSelection(groupCases)}
                        scroll={{ x: 'max-content' }}
                        locale={{ emptyText: '该测试点下暂无生成用例' }}
                        size="small"
                      />
                    ),
                  };
                }),
                ...(grouped.unmatched.length > 0 ? [{
                  key: 'unmatched',
                  label: renderUnmatchedPanelHeader(grouped.unmatched),
                  children: (
                    <Table
                      rowKey="id"
                      columns={columns}
                      dataSource={grouped.unmatched}
                      loading={loading}
                      pagination={false}
                      rowSelection={groupRowSelection(grouped.unmatched)}
                      scroll={{ x: 'max-content' }}
                      locale={{ emptyText: '暂无未匹配用例' }}
                      size="small"
                    />
                  ),
                }] : []),
              ]}
            />
          </div>
        </main>
      </div>

      <Modal
        title="全部测试点"
        open={allScenesModalOpen}
        onCancel={() => setAllScenesModalOpen(false)}
        footer={null}
        width={600}
      >
        <div style={{ maxHeight: 500, overflow: 'auto' }}>
          {scenes.map((s) => (
            <div key={s.index} style={{ padding: '8px 0', borderBottom: '1px solid #f0f0f0' }}>
              <Text strong>[{s.index}]</Text>
              <Text style={{ marginLeft: 8 }}>{s.scene}</Text>
              {s.requirement && <Tag style={{ marginLeft: 8 }}>{s.requirement}</Tag>}
            </div>
          ))}
        </div>
      </Modal>

      <Modal
        title={regenTarget?.type === 'scene' ? '重新生成该测试点的用例' : '重新生成此用例'}
        open={regenTarget != null}
        onCancel={requestCloseRegenerate}
        onOk={handleRegenConfirm}
        confirmLoading={regenLoading}
        okText="重新生成"
        cancelText="取消"
        width={560}
        destroyOnHidden
      >
        {regenTarget && (
          <div style={{ marginBottom: 12 }}>
            <Text type="secondary">
              {regenTarget.type === 'scene'
                ? `测试点：[${regenTarget.sceneIndex}] ${regenTarget.scene}（将替换该测试点下全部用例）`
                : `用例：${regenTarget.title}`}
            </Text>
          </div>
        )}
        <GenerationModelSelect value={regenModelId} onChange={setRegenModelId} />
        <Input.TextArea
          placeholder="可选：用一句话告诉 AI 如何重新生成，例如「补充越权访问校验」「步骤更细一点」「覆盖空值和超长输入边界」。留空则按原规则重新生成。"
          value={regenInstruction}
          onChange={(e) => setRegenInstruction(e.target.value)}
          rows={5}
          maxLength={2000}
          showCount
        />
      </Modal>
    </Drawer>
  );
}
