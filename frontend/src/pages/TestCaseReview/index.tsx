import { useState, useEffect, useCallback, useMemo } from 'react';
import {
  Drawer, Button, Table, Tag, Space, Select, message, Row, Col,
  Typography, Card, Popconfirm, Collapse, Alert, Tree, Checkbox, Modal, Input,
} from 'antd';
import type { TableRowSelection } from 'antd/es/table/interface';
import type { DataNode } from 'antd/es/tree';
import {
  CloseOutlined, CheckCircleOutlined, CloseCircleOutlined,
  ExclamationCircleOutlined, ReloadOutlined, UndoOutlined,
} from '@ant-design/icons';
import {
  getOutlineScenes, getOutlineTestCases, matchTestCase,
  approveTestCase, batchApproveTestCases, finishOutlineReview,
  regenerateTestCase, regenerateScene,
} from '@/api/testcase';
import ActionButtonGroup from '@/components/ActionButtonGroup';

const { Title, Text } = Typography;
const { Panel } = Collapse;

interface Scene {
  index: number;
  scene: string;
  requirement?: string;
  iteration_version?: string;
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
  const [activeKeys, setActiveKeys] = useState<(number | string)[]>([]);
  const [expandedTreeKeys, setExpandedTreeKeys] = useState<string[]>([]);
  const [allScenesModalOpen, setAllScenesModalOpen] = useState(false);

  // 重新生成指令弹窗（单条用例 / 单测试点共用）
  const [regenTarget, setRegenTarget] = useState<
    { type: 'case'; id: number; title: string } | { type: 'scene'; sceneIndex: number; scene: string } | null
  >(null);
  const [regenInstruction, setRegenInstruction] = useState('');
  const [regenLoading, setRegenLoading] = useState(false);

  const fetchData = useCallback(async () => {
    if (!outlineId) return;
    setLoading(true);
    try {
      const [scenesRes, casesRes] = await Promise.all([
        getOutlineScenes(outlineId),
        getOutlineTestCases(outlineId, { limit: 500 }),
      ]);
      const loadedScenes: Scene[] = (Array.isArray(scenesRes) ? scenesRes : scenesRes?.data) || [];
      const loadedCases: TestCaseItem[] = casesRes.items || [];
      setScenes(loadedScenes);
      setCases(loadedCases);
      setSelectedRowKeys([]);

      const keys: (number | string)[] = loadedScenes.map((s) => s.index);
      const hasUnmatched = loadedCases.some(
        (c) =>
          c.scene_index == null ||
          !loadedScenes.some((s) => s.index === c.scene_index)
      );
      if (hasUnmatched) keys.push('unmatched');
      setActiveKeys(keys);
      setExpandedTreeKeys(loadedScenes.map((s) => `scene-${s.index}`));
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '加载审批数据失败');
    } finally {
      setLoading(false);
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
    cases.forEach((c) => {
      const idx = c.scene_index ?? -1;
      if (!stats[idx]) stats[idx] = { total: 0, approved: 0, rejected: 0 };
      stats[idx].total += 1;
      if (c.approval_status === 'approved') stats[idx].approved += 1;
      if (c.approval_status === 'rejected') stats[idx].rejected += 1;
    });
    return stats;
  }, [cases]);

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

  const handleJumpToScene = (sceneIndex: number) => {
    // 展开对应折叠面板
    setActiveKeys((prev) => (prev.includes(sceneIndex) ? prev : [...prev, sceneIndex]));
    // 展开左侧树节点
    setExpandedTreeKeys((prev) => {
      const key = `scene-${sceneIndex}`;
      return prev.includes(key) ? prev : [...prev, key];
    });
    // 平滑滚动到场景标题
    setTimeout(() => {
      document
        .getElementById(`scene-header-${sceneIndex}`)
        ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 50);
  };

  const handleMatch = async (caseId: number, sceneIndex: number) => {
    try {
      // 拦截器已解包，res 即用例对象本身（含新的 scene_index/match_status/matched_by）
      const updated = await matchTestCase(caseId, sceneIndex);
      setCases((prev) =>
        prev.map((c) => (c.id === caseId ? { ...c, ...updated } : c))
      );
      // 确保目标分组面板展开，避免用例“移动后看不到”（additive，不收起其它面板）
      const targetKey: number | string = sceneIndex === -1 ? 'unmatched' : sceneIndex;
      setActiveKeys((prev) => (prev.includes(targetKey) ? prev : [...prev, targetKey]));
      message.success('匹配已更新');
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '匹配失败');
    }
  };

  const handleApprove = async (caseId: number, status: 'approved' | 'rejected') => {
    try {
      await approveTestCase(caseId, status);
      setCases((prev) =>
        prev.map((c) => (c.id === caseId ? { ...c, approval_status: status } : c))
      );
      message.success('审批已更新');
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '审批失败');
    }
  };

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
        await regenerateTestCase(regenTarget.id, regenInstruction);
        message.success('用例已重新生成');
      } else if (outlineId != null) {
        const res = await regenerateScene(outlineId, regenTarget.sceneIndex, regenInstruction);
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
      const targetKey: number | string = sceneIndex === -1 ? 'unmatched' : sceneIndex;
      setActiveKeys((prev) => (prev.includes(targetKey) ? prev : [...prev, targetKey]));
      setSelectedRowKeys([]);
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
    [sceneOptions]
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

  const handleCollapseChange = (keys: string | string[] | number | number[]) => {
    if (Array.isArray(keys)) {
      setActiveKeys(keys);
    } else {
      setActiveKeys([keys]);
    }
  };

  const handleTreeSelect = (selectedKeys: React.Key[]) => {
    const key = String(selectedKeys[0] || '');
    if (!key) return;

    if (key.startsWith('scene-')) {
      const idx = Number(key.replace('scene-', ''));
      setActiveKeys((prev) => (prev.includes(idx) ? prev : [...prev, idx]));
      setTimeout(() => {
        const el = document.getElementById(`scene-header-${idx}`);
        el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }, 50);
    } else if (key.startsWith('req-')) {
      const req = key.replace('req-', '');
      const reqSceneIndexes = requirementGroups
        .find((g) => g.requirement === req)
        ?.scenes.map((s) => s.index) || [];
      setActiveKeys((prev) => Array.from(new Set([...prev, ...reqSceneIndexes])));
    }
  };

  const handleExpandAll = () => {
    const keys: (number | string)[] = scenes.map((s) => s.index);
    if (grouped.unmatched.length > 0) keys.push('unmatched');
    setActiveKeys(keys);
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

  return (
    <Drawer
      title={
        <div>
          <Title level={5} style={{ margin: 0 }}>测试用例审批</Title>
          {outlineTitle && <Text type="secondary">{outlineTitle}</Text>}
        </div>
      }
      placement="right"
      width="90%"
      onClose={onClose}
      open={visible}
      footer={
        <Space>
          <Button onClick={onClose}>关闭</Button>
          <Popconfirm
            title="确认完成审批？"
            description="完成后将更新大纲审批状态"
            onConfirm={() => handleFinish('approved')}
          >
            <Button type="primary" icon={<CheckCircleOutlined />} loading={submitting}>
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
      <Row gutter={16} style={{ height: '100%' }}>
        <Col span={6} style={{ borderRight: '1px solid #f0f0f0', paddingRight: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
            <Title level={5} style={{ margin: 0 }}>大纲测试点</Title>
            <Button size="small" onClick={() => setAllScenesModalOpen(true)}>
              查看全部测试点
            </Button>
          </div>
          <div style={{ marginBottom: 12 }}>
            <Button
              size="small"
              type="primary"
              onClick={handleExpandAll}
              block
            >
              全部用例 ({cases.length})
            </Button>
          </div>
          <div style={{ maxHeight: 'calc(100vh - 240px)', overflow: 'auto' }}>
            <Tree
              treeData={treeData}
              expandedKeys={expandedTreeKeys}
              onExpand={(keys) => setExpandedTreeKeys(keys as string[])}
              onSelect={handleTreeSelect}
              selectable
              showLine
            />
          </div>
        </Col>

        <Col span={18} style={{ position: 'relative' }}>
          <Title level={5}>按测试点分组查看</Title>

          {uncoveredScenes.length > 0 && (
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 16 }}
              message={`有 ${uncoveredScenes.length} 个测试点尚未生成用例，请检查是否遗漏`}
              description={
                <Space wrap>
                  {uncoveredScenes.map((s) => (
                    <Button
                      key={s.index}
                      type="link"
                      size="small"
                      onClick={() => handleJumpToScene(s.index)}
                    >
                      [{s.index}] {s.scene}
                    </Button>
                  ))}
                </Space>
              }
            />
          )}

          {selectedRowKeys.length > 0 && (
            <Card
              size="small"
              style={{
                marginBottom: 16,
                position: 'sticky',
                top: 0,
                zIndex: 10,
                background: 'var(--huitest-info-light)',
                borderColor: 'var(--huitest-primary)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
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
            </Card>
          )}

          <Collapse activeKey={activeKeys} onChange={handleCollapseChange}>
            {scenes.map((s) => {
              const groupCases = grouped.map[s.index] || [];
              return (
                <Panel header={renderScenePanelHeader(s, groupCases)} key={s.index}>
                  <Table
                    rowKey="id"
                    columns={columns}
                    dataSource={groupCases}
                    loading={loading}
                    pagination={false}
                    rowSelection={groupRowSelection(groupCases)}
                    scroll={{ x: 'max-content' }}
                    locale={{ emptyText: '该测试点下暂无生成用例' }}
                    size="small"
                  />
                </Panel>
              );
            })}
            {grouped.unmatched.length > 0 && (
              <Panel header={renderUnmatchedPanelHeader(grouped.unmatched)} key="unmatched">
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
              </Panel>
            )}
          </Collapse>
        </Col>
      </Row>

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
        onCancel={() => { setRegenTarget(null); setRegenInstruction(''); }}
        onOk={handleRegenConfirm}
        confirmLoading={regenLoading}
        okText="重新生成"
        cancelText="取消"
        width={560}
        destroyOnClose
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
