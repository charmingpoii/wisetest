import { useState, useEffect, useCallback, useMemo } from 'react';
import {
  Card, Tree, List, Input, Empty, Spin, Button, Tag, message, Tabs, Descriptions, Badge,
} from 'antd';
import {
  FolderOutlined, FolderOpenOutlined, FileTextOutlined,
  ReadOutlined, ReloadOutlined, BookOutlined,
  BranchesOutlined, MedicineBoxOutlined,
} from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import { useAuthStore } from '@/stores/authStore';
import './index.css';
import {
  getDocuments, getCategoryTree, getDocumentWiki, convertDocumentWiki,
} from '@/api/document';
import {
  getWikiPages, getWikiPageDetail, getWikiGraph, getWikiHealth,
  WikiPageItem, WikiGraph, WikiHealth,
} from '@/api/wiki';
import FilePreview from '@/components/FilePreview';
import PageHeader from '@/components/PageHeader';
import StatusTag from '@/components/StatusTag';

const wikiStatusMap: Record<string, { text: string; color: string }> = {
  pending: { text: '待生成', color: 'warning' },
  processing: { text: '生成中', color: 'processing' },
  completed: { text: '已完成', color: 'success' },
  failed: { text: '失败', color: 'error' },
};

const wikiTypeMap: Record<string, { text: string; color: string }> = {
  source: { text: '来源', color: 'blue' },
  entity: { text: '实体', color: 'green' },
  concept: { text: '概念', color: 'purple' },
  comparison: { text: '对比', color: 'orange' },
  index: { text: '索引', color: 'cyan' },
  log: { text: '日志', color: 'default' },
};

interface DocumentItem {
  id: number;
  original_name: string;
  file_type: string;
  category_id?: number;
  category_name?: string;
  wiki_status?: string;
  wiki_error_message?: string;
}

export default function Wiki() {
  const [activeTab, setActiveTab] = useState('preview');
  const { hasPermission } = useAuthStore();

  // Document list state
  const [categories, setCategories] = useState<any[]>([]);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(false);
  const [selectedCategoryId, setSelectedCategoryId] = useState<string | null>(null);
  const [selectedDocId, setSelectedDocId] = useState<number | null>(null);
  const [searchText, setSearchText] = useState('');

  // Wiki summary state
  const [loadingWiki, setLoadingWiki] = useState(false);
  const [wikiContent, setWikiContent] = useState('');
  const [wikiStatus, setWikiStatus] = useState<string>('pending');
  const [wikiError, setWikiError] = useState<string>('');
  const [converting, setConverting] = useState(false);

  // Knowledge base state
  const [wikiPages, setWikiPages] = useState<WikiPageItem[]>([]);
  const [wikiTotal, setWikiTotal] = useState(0);
  const [loadingWikiPages, setLoadingWikiPages] = useState(false);
  const [wikiPageKeyword, setWikiPageKeyword] = useState('');
  const [wikiPageType, setWikiPageType] = useState<string | null>(null);
  const [selectedWikiSlug, setSelectedWikiSlug] = useState<string | null>(null);
  const [selectedWikiPage, setSelectedWikiPage] = useState<WikiPageItem | null>(null);
  const [loadingWikiDetail, setLoadingWikiDetail] = useState(false);

  // Graph & health state
  const [wikiGraph, setWikiGraph] = useState<WikiGraph | null>(null);
  const [loadingGraph, setLoadingGraph] = useState(false);
  const [wikiHealth, setWikiHealth] = useState<WikiHealth | null>(null);
  const [loadingHealth, setLoadingHealth] = useState(false);

  const fetchCategories = useCallback(async () => {
    try {
      const res = await getCategoryTree();
      const tree = Array.isArray(res) ? res : res?.data || [];
      setCategories(tree);
    } catch (e: any) {
      console.error('获取分类失败:', e?.message || e);
    }
  }, []);

  const fetchDocuments = useCallback(async () => {
    setLoadingDocs(true);
    try {
      const params: any = { limit: 100 };
      if (selectedCategoryId && selectedCategoryId !== 'all') {
        params.category_id = Number(selectedCategoryId);
      }
      if (searchText.trim()) {
        params.keyword = searchText.trim();
      }
      const res = await getDocuments(params);
      setDocuments(res.items || []);
    } catch (e: any) {
      message.error('获取文档失败');
    } finally {
      setLoadingDocs(false);
    }
  }, [selectedCategoryId, searchText]);

  const fetchWiki = useCallback(async (docId: number) => {
    setLoadingWiki(true);
    try {
      const res = await getDocumentWiki(docId);
      const data = res.data || res;
      setWikiContent(data.wiki_content || '');
      setWikiStatus(data.wiki_status || 'pending');
      setWikiError(data.wiki_error_message || '');
    } catch (e: any) {
      message.error('获取 Wiki 内容失败');
    } finally {
      setLoadingWiki(false);
    }
  }, []);

  useEffect(() => {
    fetchCategories();
  }, [fetchCategories]);

  useEffect(() => {
    fetchDocuments();
  }, [fetchDocuments]);

  useEffect(() => {
    if (selectedDocId) {
      fetchWiki(selectedDocId);
    } else {
      setWikiContent('');
      setWikiStatus('pending');
      setWikiError('');
    }
  }, [selectedDocId, fetchWiki]);

  const buildTreeData = (nodes: any[]): any[] => {
    if (!Array.isArray(nodes)) return [];
    return nodes.map((n) => ({
      title: n.name,
      key: String(n.id),
      icon: ({ selected }: any) => (selected ? <FolderOpenOutlined /> : <FolderOutlined />),
      children: n.children?.length ? buildTreeData(n.children) : undefined,
    }));
  };

  const treeData = useMemo(() => [
    { title: '全部文档', key: 'all', icon: <FolderOutlined /> },
    ...buildTreeData(categories),
  ], [categories]);

  const selectedDoc = useMemo(() =>
    documents.find((d) => d.id === selectedDocId),
  [documents, selectedDocId]);

  const handleConvert = async () => {
    if (!selectedDocId) return;
    setConverting(true);
    try {
      await convertDocumentWiki(selectedDocId);
      message.success('Wiki 转换已启动');
      setWikiStatus('processing');
      const interval = setInterval(async () => {
        try {
          const res = await getDocumentWiki(selectedDocId);
          const data = res.data || res;
          if (data.wiki_status === 'completed' || data.wiki_status === 'failed') {
            clearInterval(interval);
            setWikiContent(data.wiki_content || '');
            setWikiStatus(data.wiki_status);
            setWikiError(data.wiki_error_message || '');
            if (data.wiki_status === 'completed') {
              message.success('Wiki 生成成功');
            } else {
              message.error('Wiki 生成失败');
            }
          }
        } catch {
          clearInterval(interval);
        }
      }, 2000);
      setTimeout(() => clearInterval(interval), 60000);
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '转换失败');
    } finally {
      setConverting(false);
    }
  };

  // Knowledge base handlers
  const fetchWikiPages = useCallback(async () => {
    setLoadingWikiPages(true);
    try {
      const params: any = { limit: 100 };
      if (wikiPageKeyword.trim()) params.keyword = wikiPageKeyword.trim();
      if (wikiPageType) params.page_type = wikiPageType;
      const res = await getWikiPages(params);
      const data = res.data || res;
      setWikiPages(data.items || []);
      setWikiTotal(data.total || 0);
    } catch (e: any) {
      message.error('获取 Wiki 页面失败');
    } finally {
      setLoadingWikiPages(false);
    }
  }, [wikiPageKeyword, wikiPageType]);

  useEffect(() => {
    if (activeTab === 'knowledge') {
      fetchWikiPages();
    }
  }, [activeTab, fetchWikiPages]);

  useEffect(() => {
    if (!selectedWikiSlug) {
      setSelectedWikiPage(null);
      return;
    }
    setLoadingWikiDetail(true);
    getWikiPageDetail(selectedWikiSlug)
      .then((res: any) => {
        const data = res.data || res;
        setSelectedWikiPage(data);
      })
      .catch(() => message.error('获取 Wiki 详情失败'))
      .finally(() => setLoadingWikiDetail(false));
  }, [selectedWikiSlug]);

  useEffect(() => {
    if (activeTab === 'graph') {
      setLoadingGraph(true);
      getWikiGraph()
        .then((res: any) => {
          const data = res.data || res;
          setWikiGraph(data);
        })
        .catch(() => message.error('获取链接图失败'))
        .finally(() => setLoadingGraph(false));
    }
  }, [activeTab]);

  useEffect(() => {
    if (activeTab === 'health') {
      setLoadingHealth(true);
      getWikiHealth()
        .then((res: any) => {
          const data = res.data || res;
          setWikiHealth(data);
        })
        .catch(() => message.error('获取健康检查失败'))
        .finally(() => setLoadingHealth(false));
    }
  }, [activeTab]);

  const typeFilters = [
    { key: 'all', label: '全部' },
    { key: 'source', label: '来源' },
    { key: 'entity', label: '实体' },
    { key: 'concept', label: '概念' },
    { key: 'comparison', label: '对比' },
    { key: 'index', label: '索引' },
    { key: 'log', label: '日志' },
  ];

  const renderDocumentSidebar = () => (
    <div className="wiki-sidebar-card">
      <Card bodyStyle={{ padding: '12px' }}>
        <Input.Search
          placeholder="搜索文档"
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
          onSearch={() => fetchDocuments()}
          style={{ marginBottom: 12 }}
          allowClear
        />
        <Tree
          treeData={treeData}
          selectedKeys={selectedCategoryId ? [selectedCategoryId] : ['all']}
          defaultExpandAll
          onSelect={(keys) => {
            const key = keys[0] as string;
            setSelectedCategoryId(key || 'all');
            setSelectedDocId(null);
          }}
        />
        <div style={{ marginTop: 16, fontWeight: 500, color: '#374151' }}>文档列表</div>
        <List
          loading={loadingDocs}
          dataSource={documents}
          locale={{ emptyText: '暂无文档' }}
          style={{ marginTop: 8 }}
          renderItem={(item) => (
            <List.Item
              onClick={() => setSelectedDocId(item.id)}
              style={{
                cursor: 'pointer',
                padding: '8px 12px',
                borderRadius: 6,
                background: selectedDocId === item.id ? '#eff6ff' : 'transparent',
              }}
            >
              <div style={{ overflow: 'hidden' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <FileTextOutlined style={{ color: '#6b7280' }} />
                  <span
                    style={{
                      fontSize: 14,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                      color: selectedDocId === item.id ? '#2563eb' : '#111827',
                    }}
                    title={item.original_name}
                  >
                    {item.original_name}
                  </span>
                </div>
                <div style={{ marginTop: 4, display: 'flex', gap: 8, alignItems: 'center' }}>
                  <Tag>{item.file_type}</Tag>
                  <StatusTag status={item.wiki_status || 'pending'} mapping={wikiStatusMap} />
                </div>
              </div>
            </List.Item>
          )}
        />
      </Card>
    </div>
  );

  const renderPreviewPanel = () => (
    <div className="wiki-content-card">
      <Card bodyStyle={{ padding: '24px' }} title={selectedDoc ? selectedDoc.original_name : '文档预览'}>
        {!selectedDocId ? (
          <Empty description="请选择左侧文档查看预览" />
        ) : selectedDoc ? (
          <FilePreview documentId={selectedDoc.id} fileType={selectedDoc.file_type} />
        ) : (
          <Empty description="文档不存在" />
        )}
      </Card>
    </div>
  );

  const renderSummaryPanel = () => (
    <Card
      className="wiki-sidebar-right"
      style={{ flex: 1, minWidth: 0, height: '100%' }}
      bodyStyle={{ padding: '24px' }}
      title={
        selectedDoc
          ? (
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span>{selectedDoc.original_name}</span>
              {wikiStatus !== 'completed' && hasPermission('document:update') && (
                <Button
                  type="primary"
                  size="small"
                  icon={<ReadOutlined />}
                  loading={converting || wikiStatus === 'processing'}
                  onClick={handleConvert}
                >
                  {wikiStatus === 'processing' ? '生成中' : '生成 Wiki'}
                </Button>
              )}
            </div>
          )
          : '概要 Wiki'
      }
    >
      {loadingWiki ? (
        <Spin size="large" style={{ display: 'block', marginTop: 100 }} />
      ) : !selectedDocId ? (
        <Empty description="请选择左侧文档查看 Wiki 摘要" />
      ) : wikiStatus === 'failed' ? (
        <Empty
          description={
            <div>
              <div>Wiki 生成失败</div>
              {wikiError && <div style={{ color: '#ef4444', marginTop: 8, fontSize: 12 }}>{wikiError}</div>}
              {hasPermission('document:update') && (
                <Button
                  type="primary"
                  size="small"
                  style={{ marginTop: 16 }}
                  icon={<ReloadOutlined />}
                  loading={converting}
                  onClick={handleConvert}
                >
                  重新生成
                </Button>
              )}
            </div>
          }
        />
      ) : !wikiContent ? (
        <Empty
          description={
            <div>
              <div>该文档尚未生成 Wiki 摘要</div>
              {hasPermission('document:update') && (
                <Button
                  type="primary"
                  size="small"
                  style={{ marginTop: 16 }}
                  icon={<ReadOutlined />}
                  loading={converting || wikiStatus === 'processing'}
                  onClick={handleConvert}
                >
                  {wikiStatus === 'processing' ? '生成中' : '生成 Wiki'}
                </Button>
              )}
            </div>
          }
        />
      ) : (
        <div className="markdown-body">
          <ReactMarkdown>{wikiContent}</ReactMarkdown>
        </div>
      )}
    </Card>
  );

  const renderKnowledgeBase = () => (
    <div style={{ display: 'flex', gap: 16, height: '100%', overflow: 'hidden' }}>
      <Card
        className="wiki-sidebar"
        style={{ width: 320, flexShrink: 0, height: '100%' }}
        bodyStyle={{ padding: '12px' }}
        title={
          <div>
            <div>Wiki 页面</div>
            <div style={{ fontSize: 12, color: '#6b7280', fontWeight: 'normal' }}>
              共 {wikiTotal} 条
            </div>
          </div>
        }
      >
        <Input.Search
          placeholder="搜索页面标题"
          value={wikiPageKeyword}
          onChange={(e) => setWikiPageKeyword(e.target.value)}
          onSearch={() => fetchWikiPages()}
          style={{ marginBottom: 12 }}
          allowClear
        />
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
          {typeFilters.map((f) => (
            <Tag
              key={f.key}
              color={(wikiPageType || 'all') === f.key ? 'blue' : undefined}
              style={{ cursor: 'pointer' }}
              onClick={() => setWikiPageType(f.key === 'all' ? null : f.key)}
            >
              {f.label}
            </Tag>
          ))}
        </div>
        <List
          loading={loadingWikiPages}
          dataSource={wikiPages}
          locale={{ emptyText: '暂无 Wiki 页面' }}
          renderItem={(item) => (
            <List.Item
              onClick={() => setSelectedWikiSlug(item.slug)}
              style={{
                cursor: 'pointer',
                padding: '8px 12px',
                borderRadius: 6,
                background: selectedWikiSlug === item.slug ? '#eff6ff' : 'transparent',
              }}
            >
              <div style={{ overflow: 'hidden', width: '100%' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <span
                    style={{
                      fontSize: 14,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                      color: selectedWikiSlug === item.slug ? '#2563eb' : '#111827',
                      flex: 1,
                    }}
                    title={item.title}
                  >
                    {item.title}
                  </span>
                  <StatusTag status={item.type} mapping={wikiTypeMap} />
                </div>
                <div style={{ marginTop: 4, fontSize: 12, color: '#6b7280' }}>
                  {item.path}
                </div>
              </div>
            </List.Item>
          )}
        />
      </Card>

      <Card
        className="wiki-sidebar-right"
        style={{ flex: 1, minWidth: 0, height: '100%' }}
        bodyStyle={{ padding: '24px' }}
        title={selectedWikiPage ? selectedWikiPage.title : '页面详情'}
      >
        {loadingWikiDetail ? (
          <Spin size="large" style={{ display: 'block', marginTop: 100 }} />
        ) : !selectedWikiPage ? (
          <Empty description="请选择左侧 Wiki 页面查看详情" />
        ) : (
          <div className="markdown-body">
            <div style={{ marginBottom: 16 }}>
              <Tag>slug: {selectedWikiPage.slug}</Tag>
              <Tag>type: {selectedWikiPage.type}</Tag>
              {selectedWikiPage.tags?.map((t) => <Tag key={t}>{t}</Tag>)}
            </div>
            <ReactMarkdown>{selectedWikiPage.content || '（无内容）'}</ReactMarkdown>
          </div>
        )}
      </Card>
    </div>
  );

  const renderGraph = () => (
    <Card style={{ flex: 1, height: '100%' }} bodyStyle={{ overflow: 'auto' }}>
      {loadingGraph ? (
        <Spin size="large" style={{ display: 'block', marginTop: 100 }} />
      ) : !wikiGraph ? (
        <Empty description="暂无链接图数据" />
      ) : (
        <div>
          <Descriptions title="节点" bordered column={1} size="small">
            {wikiGraph.nodes.map((n) => (
              <Descriptions.Item key={n.id} label={n.title}>
                <Tag>{n.type}</Tag> slug: {n.slug}
              </Descriptions.Item>
            ))}
          </Descriptions>
          <Descriptions title="边" bordered column={1} size="small" style={{ marginTop: 24 }}>
            {wikiGraph.edges.map((e, idx) => (
              <Descriptions.Item key={idx} label={`${e.source} → ${e.target || '?'}`}>
                {e.target_title}
              </Descriptions.Item>
            ))}
          </Descriptions>
        </div>
      )}
    </Card>
  );

  const renderHealth = () => (
    <Card style={{ flex: 1, height: '100%' }} bodyStyle={{ overflow: 'auto' }}>
      {loadingHealth ? (
        <Spin size="large" style={{ display: 'block', marginTop: 100 }} />
      ) : !wikiHealth ? (
        <Empty description="暂无健康检查数据" />
      ) : (
        <div>
          <Card size="small" title="一致性检查" style={{ marginBottom: 16 }}>
            <Badge count={wikiHealth.consistency.issue_count} style={{ marginRight: 8 }} />
            问题数：{wikiHealth.consistency.issue_count}
          </Card>
          <Card size="small" title="完整性检查" style={{ marginBottom: 16 }}>
            <Badge count={wikiHealth.completeness.issue_count} style={{ marginRight: 8 }} />
            问题数：{wikiHealth.completeness.issue_count}
          </Card>
          <Card size="small" title="孤岛检测" style={{ marginBottom: 16 }}>
            <Badge count={wikiHealth.islands.issue_count} style={{ marginRight: 8 }} />
            孤岛页面数：{wikiHealth.islands.issue_count}
          </Card>
          <Card size="small" title="跨目录统计" style={{ marginBottom: 16 }}>
            <div>
              {Object.entries(wikiHealth.cross_directory.page_counts).map(([type, count]) => (
                <Tag key={type}>{type}: {count}</Tag>
              ))}
            </div>
            {wikiHealth.cross_directory.notes.length > 0 && (
              <div style={{ marginTop: 8, color: '#ef4444' }}>
                {wikiHealth.cross_directory.notes.join('；')}
              </div>
            )}
          </Card>
        </div>
      )}
    </Card>
  );

  const tabItems = [
    {
      key: 'preview',
      label: (
        <span>
          <FileTextOutlined /> 文档预览
        </span>
      ),
      children: (
        <div className="wiki-tab-content">
          {renderDocumentSidebar()}
          {renderPreviewPanel()}
        </div>
      ),
    },
    {
      key: 'summary',
      label: (
        <span>
          <BookOutlined /> 概要 Wiki
        </span>
      ),
      children: (
        <div className="wiki-tab-content">
          {renderDocumentSidebar()}
          {renderSummaryPanel()}
        </div>
      ),
    },
    {
      key: 'knowledge',
      label: (
        <span>
          <BookOutlined /> 知识库
        </span>
      ),
      children: renderKnowledgeBase(),
    },
    {
      key: 'graph',
      label: (
        <span>
          <BranchesOutlined /> 链接图
        </span>
      ),
      children: renderGraph(),
    },
    {
      key: 'health',
      label: (
        <span>
          <MedicineBoxOutlined /> 健康检查
        </span>
      ),
      children: renderHealth(),
    },
  ];

  return (
    <div className="wiki-page" style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <PageHeader title="Wiki 知识库" subtitle="文档预览与 AI 概要" />
      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={tabItems}
        style={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0 }}
      />
    </div>
  );
}
