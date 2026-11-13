import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Drawer,
  Empty,
  Grid,
  Input,
  List,
  Skeleton,
  Space,
  Tabs,
  Tag,
  Tooltip,
  Tree,
  Typography,
  message,
} from 'antd';
import {
  BookOutlined,
  CommentOutlined,
  DeleteOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  FolderOpenOutlined,
  FolderOutlined,
  HighlightOutlined,
  LeftOutlined,
  LikeOutlined,
  MessageOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import {
  DocumentChunk,
  createDocumentPreviewSession,
  getCategoryTree,
  getDocumentChunkContext,
  getDocumentChunks,
  getDocumentPreviewFile,
  getDocuments,
  reindexDocument,
} from '@/api/document';
import {
  WikiAnchor,
  WikiNote,
  createDocumentNote,
  deleteDocumentNote,
  getDocumentNotes,
  updateDocumentNote,
} from '@/api/wikiNote';
import FilePreview from '@/components/FilePreview';
import EvaluationPanel from '@/components/EvaluationPanel';
import VisibilityRadio from '@/components/VisibilityRadio';
import { useAuthStore } from '@/stores/authStore';
import { useRagChatStore } from '@/stores/ragChatStore';

import './index.css';

interface CategoryNode { id: number; name: string; children?: CategoryNode[] }
interface DocumentItem {
  id: number;
  original_name: string;
  file_type: string;
  status: string;
  parse_status?: string;
  parse_error?: string;
  index_status?: string;
  index_error?: string;
  preview_status?: string;
  chunk_count?: number;
  category_name?: string;
}
type ToolPanel = 'chunks' | 'notes' | 'evaluation';

interface TextSelection {
  text: string;
  anchor: WikiAnchor;
  x: number;
  y: number;
}

const mapCategories = (nodes: CategoryNode[]): any[] => nodes.map((node) => ({
  key: String(node.id),
  title: node.name,
  icon: <FolderOutlined />,
  children: mapCategories(node.children || []),
}));

const statusLabel = (status?: string) => ({
  completed: '已就绪',
  processing: '处理中',
  pending: '等待处理',
  failed: '处理失败',
  not_required: '无需转换',
}[status || ''] || status || '未知');

const statusColor = (status?: string) => status === 'completed'
  ? 'success'
  : status === 'failed' ? 'error' : status === 'not_required' ? 'default' : 'processing';

export default function DocumentPreviewWorkspace() {
  const screens = Grid.useBreakpoint();
  const narrow = !screens.lg;
  const navigate = useNavigate();
  const currentUser = useAuthStore((state) => state.user);
  const setChatInput = useRagChatStore((state) => state.setInput);
  const viewerRef = useRef<HTMLDivElement>(null);
  const [categories, setCategories] = useState<CategoryNode[]>([]);
  const [categoryId, setCategoryId] = useState<number>();
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [openDocuments, setOpenDocuments] = useState<DocumentItem[]>([]);
  const [activeKey, setActiveKey] = useState('library');
  const [documentQuery, setDocumentQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [toolPanel, setToolPanel] = useState<ToolPanel>();
  const [chunks, setChunks] = useState<DocumentChunk[]>([]);
  const [chunkQuery, setChunkQuery] = useState('');
  const [selectedChunk, setSelectedChunk] = useState<DocumentChunk>();
  const [chunkLoading, setChunkLoading] = useState(false);
  const [notes, setNotes] = useState<WikiNote[]>([]);
  const [notesLoading, setNotesLoading] = useState(false);
  const [pageNoteDraft, setPageNoteDraft] = useState('');
  const [pageNoteVisibility, setPageNoteVisibility] = useState<'private' | 'public'>('private');
  const [pageNoteDirty, setPageNoteDirty] = useState(false);
  const [pageNoteSaving, setPageNoteSaving] = useState(false);
  const [selection, setSelection] = useState<TextSelection>();
  const [commentDraft, setCommentDraft] = useState('');

  const selected = useMemo(() => {
    const id = Number(activeKey.replace('document-', ''));
    return activeKey.startsWith('document-') ? openDocuments.find((item) => item.id === id) : undefined;
  }, [activeKey, openDocuments]);
  const selectedId = selected?.id;

  const loadDocuments = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const data = await getDocuments({ category_id: categoryId, keyword: documentQuery || undefined, limit: 100 });
      const items = (data.items || []) as DocumentItem[];
      setDocuments(items);
      setOpenDocuments((current) => current.map((opened) => items.find((item) => item.id === opened.id) || opened));
    } finally {
      if (!quiet) setLoading(false);
    }
  }, [categoryId, documentQuery]);

  useEffect(() => {
    getCategoryTree().then((data: any) => setCategories(data || [])).catch(() => message.error('获取文档目录失败'));
  }, []);
  useEffect(() => { loadDocuments(); }, [loadDocuments]);
  useEffect(() => {
    if (!openDocuments.some((item) => ['pending', 'processing'].includes(item.index_status || ''))) return;
    const timer = window.setInterval(() => loadDocuments(true), 5000);
    return () => window.clearInterval(timer);
  }, [loadDocuments, openDocuments]);

  const openDocument = (document: DocumentItem) => {
    setOpenDocuments((current) => current.some((item) => item.id === document.id) ? current : [...current, document]);
    setActiveKey(`document-${document.id}`);
    setToolPanel(undefined);
    setSelection(undefined);
  };

  const closeDocument = (key: string) => {
    const id = Number(key.replace('document-', ''));
    setOpenDocuments((current) => {
      const index = current.findIndex((item) => item.id === id);
      const next = current.filter((item) => item.id !== id);
      if (activeKey === key) {
        const neighbor = next[Math.max(0, index - 1)];
        setActiveKey(neighbor ? `document-${neighbor.id}` : 'library');
      }
      return next;
    });
    setToolPanel(undefined);
  };

  const loadChunks = useCallback(async () => {
    if (!selectedId) return;
    setChunkLoading(true);
    try {
      const data = await getDocumentChunks(selectedId, { limit: 200, q: chunkQuery || undefined });
      setChunks(data.items || []);
    } finally {
      setChunkLoading(false);
    }
  }, [chunkQuery, selectedId]);
  useEffect(() => { setSelectedChunk(undefined); setChunks([]); if (selectedId) loadChunks(); }, [loadChunks, selectedId]);

  const loadNotes = useCallback(async () => {
    if (!selectedId) return;
    setNotesLoading(true);
    try {
      const data = await getDocumentNotes(selectedId);
      setNotes(data.items || []);
    } finally {
      setNotesLoading(false);
    }
  }, [selectedId]);
  useEffect(() => { if (selectedId) loadNotes(); else setNotes([]); }, [loadNotes, selectedId]);

  const myPageNote = useMemo(() => notes.find((note) => note.note_type === 'page' && note.user_id === currentUser?.id), [currentUser?.id, notes]);
  useEffect(() => {
    setPageNoteDraft(myPageNote?.content || '');
    setPageNoteVisibility((myPageNote?.visibility as 'private' | 'public') || 'private');
    setPageNoteDirty(false);
  }, [myPageNote?.id, myPageNote?.content, myPageNote?.visibility, selectedId]);
  useEffect(() => {
    if (!selectedId || !pageNoteDirty) return;
    const timer = window.setTimeout(async () => {
      setPageNoteSaving(true);
      try {
        if (myPageNote) await updateDocumentNote(selectedId, myPageNote.id, { content: pageNoteDraft, visibility: pageNoteVisibility });
        else await createDocumentNote(selectedId, { note_type: 'page', content: pageNoteDraft, visibility: pageNoteVisibility });
        setPageNoteDirty(false);
        await loadNotes();
      } catch {
        message.error('笔记自动保存失败');
      } finally {
        setPageNoteSaving(false);
      }
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [loadNotes, myPageNote, pageNoteDirty, pageNoteDraft, pageNoteVisibility, selectedId]);

  useEffect(() => {
    const registry = (window as any).CSS?.highlights;
    const HighlightCtor = (window as any).Highlight;
    if (!registry || !HighlightCtor || !viewerRef.current) return;
    registry.delete('document-notes');
    const ranges: Range[] = [];
    for (const note of notes.filter((item) => item.note_type !== 'page' && item.anchor?.exact_quote)) {
      const walker = document.createTreeWalker(viewerRef.current, NodeFilter.SHOW_TEXT);
      let node: Node | null;
      while ((node = walker.nextNode())) {
        const index = (node.textContent || '').indexOf(note.anchor!.exact_quote!);
        if (index >= 0) {
          const range = document.createRange();
          range.setStart(node, index);
          range.setEnd(node, index + note.anchor!.exact_quote!.length);
          ranges.push(range);
          break;
        }
      }
    }
    if (ranges.length) registry.set('document-notes', new HighlightCtor(...ranges));
    return () => registry.delete('document-notes');
  }, [notes, selected?.id]);

  const chooseChunk = async (chunk: DocumentChunk) => {
    setSelectedChunk(chunk);
    try {
      const context = await getDocumentChunkContext(chunk.document_id, chunk.chunk_key) as any;
      setSelectedChunk(context.current || chunk);
    } catch {
      // The list item remains usable if context loading fails.
    }
    if (narrow) setToolPanel(undefined);
  };

  const setEditorSelection = (text: string) => {
    const normalized = text.trim();
    if (normalized.length < 2) return setSelection(undefined);
    setSelection({ text: normalized.slice(0, 2000), anchor: { exact_quote: normalized.slice(0, 2000) }, x: window.innerWidth / 2, y: window.innerHeight - 88 });
  };

  const captureSelection = () => {
    const browserSelection = window.getSelection();
    const text = browserSelection?.toString().trim() || '';
    if (text.length < 2 || !browserSelection?.rangeCount || !viewerRef.current) return;
    const range = browserSelection.getRangeAt(0);
    if (!viewerRef.current.contains(range.commonAncestorContainer)) return;
    const element = (range.commonAncestorContainer.nodeType === Node.TEXT_NODE ? range.commonAncestorContainer.parentElement : range.commonAncestorContainer as Element)?.closest('[data-document-block-id]') as HTMLElement | null;
    const blockText = element?.textContent || text;
    const start = Math.max(0, blockText.indexOf(text));
    const rect = range.getBoundingClientRect();
    setSelection({
      text: text.slice(0, 2000),
      anchor: {
        block_id: element?.dataset.documentBlockId,
        exact_quote: text.slice(0, 2000),
        prefix: blockText.slice(Math.max(0, start - 80), start),
        suffix: blockText.slice(start + text.length, start + text.length + 80),
        start_offset: start,
        end_offset: start + text.length,
      },
      x: Math.min(Math.max(rect.left + rect.width / 2, 150), window.innerWidth - 150),
      y: Math.max(68, rect.top - 12),
    });
  };

  const saveHighlight = async () => {
    if (!selected || !selection) return;
    await createDocumentNote(selected.id, { note_type: 'highlight', visibility: 'private', color: 'yellow', anchor: selection.anchor });
    message.success('高亮已保存');
    setSelection(undefined);
    window.getSelection()?.removeAllRanges();
    await loadNotes();
  };

  const saveComment = async () => {
    if (!selected || !selection || !commentDraft.trim()) return;
    await createDocumentNote(selected.id, { note_type: 'comment', content: commentDraft.trim(), visibility: 'private', color: 'blue', anchor: selection.anchor });
    setCommentDraft('');
    setSelection(undefined);
    window.getSelection()?.removeAllRanges();
    message.success('批注已保存');
    await loadNotes();
  };

  const askAI = () => {
    if (!selected || !selection) return;
    setChatInput(`请结合知识库解释下面这段原文。\n\n文档：${selected.original_name}\n文档 ID：${selected.id}\n\n原文：${selection.text}`);
    navigate('/knowledge/chat');
  };

  const retryIndex = async () => {
    if (!selected) return;
    await reindexDocument(selected.id);
    message.success('已提交解析与索引任务');
    await loadDocuments(true);
  };

  const downloadSource = async () => {
    if (!selected) return;
    const session = await createDocumentPreviewSession(selected.id);
    const blob = await getDocumentPreviewFile(selected.id, session.token);
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = selected.original_name;
    link.click();
    URL.revokeObjectURL(url);
  };

  const treeData = useMemo(() => [{ key: 'all', title: '全部文档', icon: <FolderOpenOutlined /> }, ...mapCategories(categories)], [categories]);
  const libraryPanel = (
    <div className="document-library-view">
      <aside className="document-category-pane">
        <div className="pane-heading"><Typography.Text strong>文档目录</Typography.Text><Typography.Text type="secondary">{documents.length} 个</Typography.Text></div>
        <Tree showIcon defaultExpandAll treeData={treeData} selectedKeys={[categoryId ? String(categoryId) : 'all']} onSelect={(keys) => setCategoryId(keys[0] && keys[0] !== 'all' ? Number(keys[0]) : undefined)} />
      </aside>
      <main className="document-library-list-pane">
        <div className="library-toolbar">
          <div><Typography.Title level={4}>原文档</Typography.Title><Typography.Text type="secondary">打开文档后会保留为独立页签</Typography.Text></div>
          <Input.Search value={documentQuery} allowClear placeholder="搜索文件名" onChange={(event) => setDocumentQuery(event.target.value)} onSearch={() => loadDocuments()} />
        </div>
        {loading ? <Skeleton active paragraph={{ rows: 10 }} /> : (
          <List
            className="document-library-list"
            dataSource={documents}
            locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无可阅读文档" /> }}
            renderItem={(item) => (
              <List.Item onClick={() => openDocument(item)} actions={[<Button key="open" type="link" onClick={() => openDocument(item)}>打开</Button>]}>
                <List.Item.Meta
                  avatar={<span className="document-type-icon"><FileTextOutlined /></span>}
                  title={<Typography.Text strong ellipsis title={item.original_name}>{item.original_name}</Typography.Text>}
                  description={<Space size={6} wrap><span>{item.category_name || '未分类'}</span><span>{item.file_type.toUpperCase()}</span><Tag color={statusColor(item.index_status)}>{statusLabel(item.index_status)}</Tag></Space>}
                />
              </List.Item>
            )}
          />
        )}
      </main>
    </div>
  );

  const chunkPanel = (
    <div className="document-tool-panel">
      <div className="tool-panel-intro"><Typography.Text>Chunk 是原文档拆分出的检索片段，用于 AI 引用、搜索和定位，不是概要内容。</Typography.Text></div>
      <Input.Search value={chunkQuery} allowClear placeholder="搜索原文片段" onChange={(event) => setChunkQuery(event.target.value)} onSearch={loadChunks} />
      {selected && chunks.length === 0 && !chunkLoading && (
        <Alert
          type={selected.index_status === 'failed' ? 'error' : 'info'}
          showIcon
          message={selected.index_status === 'failed' ? '索引失败' : '正在生成原文片段'}
          description={selected.index_error || '历史文档正在后台补建 Chunk，完成后会自动出现。'}
          action={<Button size="small" icon={<ReloadOutlined />} onClick={retryIndex}>重试</Button>}
        />
      )}
      <List
        className="chunk-list"
        loading={chunkLoading}
        dataSource={chunks}
        locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无原文片段" /> }}
        renderItem={(chunk) => (
          <List.Item className={selectedChunk?.chunk_key === chunk.chunk_key ? 'is-selected' : ''} onClick={() => chooseChunk(chunk)}>
            <div className="chunk-list-item">
              <Space size={4}><Tag>片段 {chunk.ordinal + 1}</Tag>{chunk.page_number && <Tag>第 {chunk.page_number} 页</Tag>}</Space>
              <Typography.Paragraph ellipsis={{ rows: selectedChunk?.chunk_key === chunk.chunk_key ? 10 : 4 }}>{chunk.content}</Typography.Paragraph>
              {selectedChunk?.chunk_key === chunk.chunk_key && <EvaluationPanel compact targetType="chunk" targetKey={chunk.chunk_key} title="片段评价" />}
            </div>
          </List.Item>
        )}
      />
    </div>
  );

  const annotations = notes.filter((note) => note.note_type !== 'page');
  const notesPanel = (
    <div className="document-tool-panel notes-tool-panel">
      <section className="page-note-editor">
        <div className="pane-heading"><Typography.Text strong>文档笔记</Typography.Text><Typography.Text type="secondary">{pageNoteSaving ? '保存中' : pageNoteDirty ? '等待保存' : '已保存'}</Typography.Text></div>
        <VisibilityRadio value={pageNoteVisibility} onChange={(event: any) => { setPageNoteVisibility(event.target.value); setPageNoteDirty(true); }} />
        <Input.TextArea value={pageNoteDraft} rows={8} maxLength={20000} showCount placeholder="记录对整篇原文档的理解" onChange={(event) => { setPageNoteDraft(event.target.value); setPageNoteDirty(true); }} />
      </section>
      {selection && (
        <section className="selection-comment-editor">
          <Typography.Text strong>为所选原文添加批注</Typography.Text>
          <Typography.Paragraph ellipsis={{ rows: 3 }}>“{selection.text}”</Typography.Paragraph>
          <Input.TextArea value={commentDraft} rows={3} maxLength={4000} placeholder="输入批注" onChange={(event) => setCommentDraft(event.target.value)} />
          <Button type="primary" icon={<CommentOutlined />} disabled={!commentDraft.trim()} onClick={saveComment}>保存批注</Button>
        </section>
      )}
      <div className="pane-heading"><Typography.Text strong>高亮与批注</Typography.Text><Typography.Text type="secondary">{annotations.length} 条</Typography.Text></div>
      <List
        loading={notesLoading}
        dataSource={annotations}
        locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="选择原文即可添加高亮或批注" /> }}
        renderItem={(note) => (
          <List.Item actions={note.user_id === currentUser?.id ? [<Tooltip key="delete" title="删除"><Button type="text" danger aria-label="删除笔记" icon={<DeleteOutlined />} onClick={async () => { if (!selected) return; await deleteDocumentNote(selected.id, note.id); await loadNotes(); }} /></Tooltip>] : undefined}>
            <List.Item.Meta
              avatar={note.note_type === 'comment' ? <CommentOutlined /> : <HighlightOutlined />}
              title={<Space><Typography.Text>{note.author.full_name || note.author.username || '用户'}</Typography.Text><Tag>{note.visibility === 'public' ? '公开' : '私有'}</Tag>{note.anchor_status === 'orphaned' && <Tag color="warning">待重新定位</Tag>}</Space>}
              description={<div><Typography.Paragraph ellipsis={{ rows: 3 }}>{note.anchor?.exact_quote}</Typography.Paragraph>{note.content && <Typography.Paragraph>{note.content}</Typography.Paragraph>}</div>}
            />
          </List.Item>
        )}
      />
    </div>
  );

  const documentPanel = selected ? (
    <div className="document-reading-view">
      <header className="document-reading-toolbar">
        <div className="document-reading-title">
          <Tooltip title="返回文档库"><Button type="text" aria-label="返回文档库" icon={<LeftOutlined />} onClick={() => setActiveKey('library')} /></Tooltip>
          <div><Typography.Text strong ellipsis title={selected.original_name}>{selected.original_name}</Typography.Text><Typography.Text type="secondary">原文档</Typography.Text></div>
        </div>
        <Space size={4} className="document-status-group">
          <Tag color={statusColor(selected.parse_status)}>解析 {statusLabel(selected.parse_status)}</Tag>
          <Tag color={statusColor(selected.index_status)}>索引 {statusLabel(selected.index_status)}</Tag>
        </Space>
        <Space size={2} className="document-tool-buttons">
          <Tooltip title="原文片段"><Button type={toolPanel === 'chunks' ? 'primary' : 'text'} aria-label="打开原文片段" icon={<FileSearchOutlined />} onClick={() => setToolPanel('chunks')} /></Tooltip>
          <Tooltip title="笔记与批注"><Button type={toolPanel === 'notes' ? 'primary' : 'text'} aria-label="打开笔记与批注" icon={<BookOutlined />} onClick={() => setToolPanel('notes')} /></Tooltip>
          <Tooltip title="文档评价"><Button type={toolPanel === 'evaluation' ? 'primary' : 'text'} aria-label="打开文档评价" icon={<LikeOutlined />} onClick={() => setToolPanel('evaluation')} /></Tooltip>
          <Tooltip title="重新解析与索引"><Button type="text" aria-label="重新解析与索引" icon={<ReloadOutlined />} onClick={retryIndex} /></Tooltip>
          <Tooltip title="下载原文件"><Button type="text" aria-label="下载原文件" icon={<FileTextOutlined />} onClick={downloadSource} /></Tooltip>
        </Space>
      </header>
      {(selected.parse_status === 'failed' || selected.index_status === 'failed') && <Alert banner type="error" message={selected.parse_error || selected.index_error || '文档处理失败，可从工具栏重新提交任务'} />}
      <div ref={viewerRef} className="document-file-viewer" onMouseUp={captureSelection}>
        <FilePreview documentId={selected.id} fileType={selected.file_type} targetPage={selectedChunk?.page_number} highlightText={selectedChunk?.content} onTextSelection={setEditorSelection} />
      </div>
    </div>
  ) : null;

  const tabItems = [
    { key: 'library', label: <span><FolderOpenOutlined /> 文档库</span>, closable: false, children: libraryPanel },
    ...openDocuments.map((document) => ({ key: `document-${document.id}`, label: <span title={document.original_name}><FileTextOutlined /> {document.original_name}</span>, closable: true, children: activeKey === `document-${document.id}` ? documentPanel : null })),
  ];

  return (
    <div className="document-preview-workspace">
      <Tabs type="editable-card" hideAdd activeKey={activeKey} items={tabItems} onChange={(key) => { setActiveKey(key); setToolPanel(undefined); setSelection(undefined); }} onEdit={(key, action) => action === 'remove' && closeDocument(String(key))} />
      <Drawer
        title={toolPanel === 'chunks' ? '原文片段' : toolPanel === 'notes' ? '笔记与批注' : '文档评价'}
        width={narrow ? 'min(94vw, 460px)' : 430}
        open={!!toolPanel && !!selected}
        onClose={() => setToolPanel(undefined)}
        getContainer={false}
        rootStyle={{ position: 'absolute' }}
        styles={{ body: { padding: toolPanel === 'evaluation' ? 18 : 0 } }}
      >
        {toolPanel === 'chunks' && chunkPanel}
        {toolPanel === 'notes' && notesPanel}
        {toolPanel === 'evaluation' && selected && <EvaluationPanel targetType="document" targetKey={String(selected.id)} title="原文档评价" />}
      </Drawer>
      {selection && selected && (
        <div className="document-selection-toolbar" style={{ left: selection.x, top: selection.y }}>
          <Tooltip title="高亮"><Button aria-label="高亮所选原文" icon={<HighlightOutlined />} onClick={saveHighlight} /></Tooltip>
          <Tooltip title="添加批注"><Button aria-label="批注所选原文" icon={<CommentOutlined />} onClick={() => setToolPanel('notes')} /></Tooltip>
          <Tooltip title="询问 AI"><Button type="primary" aria-label="询问 AI" icon={<MessageOutlined />} onClick={askAI} /></Tooltip>
        </div>
      )}
    </div>
  );
}
