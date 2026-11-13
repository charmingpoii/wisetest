import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Drawer, Empty, Grid, Input, List, Modal, Segmented, Select, Space, Tabs, Tag, Tooltip, Typography, message } from 'antd';
import {
  CommentOutlined,
  DeleteOutlined,
  EditOutlined,
  HighlightOutlined,
  MessageOutlined,
  ReadOutlined,
} from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import { useNavigate } from 'react-router-dom';
import { getEvaluationSummary, EvaluationSummary } from '@/api/feedback';
import { getWikiPageDetail, getWikiPages, WikiPageItem } from '@/api/wiki';
import { createWikiNote, deleteWikiNote, getWikiNotes, updateWikiNote, WikiAnchor, WikiNote } from '@/api/wikiNote';
import EvaluationPanel from '@/components/EvaluationPanel';
import { useAuthStore } from '@/stores/authStore';
import { useRagChatStore } from '@/stores/ragChatStore';

import './index.css';

const hashBlock = (value: string) => {
  let hash = 2166136261;
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return `wiki-block-${(hash >>> 0).toString(36)}`;
};

const textOf = (children: React.ReactNode): string => React.Children.toArray(children).map((child) => {
  if (typeof child === 'string' || typeof child === 'number') return String(child);
  if (React.isValidElement(child)) return textOf((child.props as any).children);
  return '';
}).join('');

const block = (tag: keyof React.JSX.IntrinsicElements) => ({ children, node, ...props }: any) => {
  const text = textOf(children).trim();
  const id = hashBlock(`${tag}:${node?.position?.start?.line || 0}:${text}`);
  return React.createElement(tag, { ...props, id, 'data-wiki-block-id': id }, children);
};

const markdownComponents = {
  h1: block('h1'), h2: block('h2'), h3: block('h3'), h4: block('h4'),
  p: block('p'), li: block('li'), blockquote: block('blockquote'), pre: block('pre'),
};

interface SelectionState { text: string; anchor: WikiAnchor; x: number; y: number }

function rangeForQuote(root: HTMLElement, quote: string): Range | null {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  let text = '';
  while (walker.nextNode()) { nodes.push(walker.currentNode as Text); text += walker.currentNode.textContent || ''; }
  const start = text.indexOf(quote);
  if (start < 0) return null;
  const end = start + quote.length;
  let cursor = 0;
  const range = document.createRange();
  for (const node of nodes) {
    const next = cursor + (node.textContent?.length || 0);
    if (start >= cursor && start <= next) range.setStart(node, start - cursor);
    if (end >= cursor && end <= next) { range.setEnd(node, end - cursor); return range; }
    cursor = next;
  }
  return null;
}

export default function WikiReaderWorkspace() {
  const navigate = useNavigate();
  const screens = Grid.useBreakpoint();
  const narrow = !screens.lg;
  const contentRef = useRef<HTMLDivElement>(null);
  const user = useAuthStore((state) => state.user);
  const setChatInput = useRagChatStore((state) => state.setInput);
  const [pages, setPages] = useState<WikiPageItem[]>([]);
  const [selected, setSelected] = useState<WikiPageItem>();
  const [keyword, setKeyword] = useState('');
  const [pageType, setPageType] = useState<string>();
  const [notes, setNotes] = useState<WikiNote[]>([]);
  const [summary, setSummary] = useState<EvaluationSummary>();
  const [selection, setSelection] = useState<SelectionState>();
  const [commentOpen, setCommentOpen] = useState(false);
  const [commentDraft, setCommentDraft] = useState('');
  const [pageNoteContent, setPageNoteContent] = useState('');
  const [pageNoteVisibility, setPageNoteVisibility] = useState<'private' | 'public'>('private');
  const [noteDirty, setNoteDirty] = useState(false);
  const [workbarOpen, setWorkbarOpen] = useState(true);
  const selectedId = selected?.id;

  const loadPages = useCallback(async () => {
    const data = await getWikiPages({ keyword: keyword || undefined, page_type: pageType, limit: 100 });
    setPages(data.items || []);
  }, [keyword, pageType]);
  useEffect(() => { loadPages().catch(() => message.error('获取 Wiki 页面失败')); }, [loadPages]);

  const loadNotes = useCallback(async () => {
    if (!selectedId) return;
    const data = await getWikiNotes(selectedId);
    setNotes(data.items || []);
  }, [selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    Promise.all([
      loadNotes(),
      getEvaluationSummary({ target_type: 'wiki_page', target_key: String(selectedId) }).then(setSummary),
    ]).catch(() => undefined);
  }, [loadNotes, selectedId]);

  const pageNote = useMemo(() => notes.find((note) => note.note_type === 'page' && note.user_id === user?.id), [notes, user?.id]);
  useEffect(() => {
    setPageNoteContent(pageNote?.content || '');
    setPageNoteVisibility(pageNote?.visibility || 'private');
    setNoteDirty(false);
  }, [pageNote?.id, pageNote?.content, pageNote?.visibility, selectedId]);

  useEffect(() => {
    if (!selectedId || !noteDirty) return;
    const timer = window.setTimeout(async () => {
      try {
        if (pageNote) await updateWikiNote(pageNote.id, { content: pageNoteContent, visibility: pageNoteVisibility });
        else await createWikiNote({ page_id: selectedId, note_type: 'page', content: pageNoteContent, visibility: pageNoteVisibility });
        setNoteDirty(false);
        await loadNotes();
      } catch { /* autosave remains dirty and retries after the next edit */ }
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [loadNotes, noteDirty, pageNote, pageNoteContent, pageNoteVisibility, selectedId]);

  useEffect(() => {
    const registry = (window.CSS as any)?.highlights;
    if (!contentRef.current || !registry) return;
    registry.delete('wiki-notes');
    const ranges: Range[] = [];
    contentRef.current.querySelectorAll('.has-wiki-note').forEach((node) => node.classList.remove('has-wiki-note'));
    notes.filter((note) => note.note_type !== 'page' && note.anchor_status !== 'orphaned').forEach((note) => {
      const anchor = note.anchor;
      if (!anchor) return;
      const root = (anchor.block_id && contentRef.current?.querySelector(`#${CSS.escape(anchor.block_id)}`)) as HTMLElement | null;
      if (root) root.classList.add('has-wiki-note');
      if (root && anchor.exact_quote) {
        const range = rangeForQuote(root, anchor.exact_quote);
        if (range) ranges.push(range);
      }
    });
    if (ranges.length) registry.set('wiki-notes', new (window as any).Highlight(...ranges));
    return () => registry.delete('wiki-notes');
  }, [notes, selected?.content]);

  const choosePage = async (page: WikiPageItem) => {
    const detail = await getWikiPageDetail(page.slug);
    setSelected(detail);
    if (narrow) setWorkbarOpen(false);
  };

  const captureSelection = () => {
    const native = window.getSelection();
    if (!native || native.isCollapsed || !native.rangeCount || !contentRef.current) { setSelection(undefined); return; }
    const range = native.getRangeAt(0);
    if (!contentRef.current.contains(range.commonAncestorContainer)) return;
    const text = native.toString().trim();
    if (!text) return;
    const element = (range.startContainer.nodeType === Node.TEXT_NODE ? range.startContainer.parentElement : range.startContainer as Element)?.closest('[data-wiki-block-id]') as HTMLElement | null;
    if (!element) return;
    if (!element.contains(range.endContainer)) return;
    const blockText = element.textContent || '';
    const start = Math.max(0, blockText.indexOf(text));
    const rect = range.getBoundingClientRect();
    setSelection({
      text,
      x: Math.min(window.innerWidth - 160, Math.max(12, rect.left + rect.width / 2 - 72)),
      y: Math.max(12, rect.top - 44),
      anchor: {
        block_id: element.dataset.wikiBlockId,
        exact_quote: text,
        prefix: blockText.slice(Math.max(0, start - 32), start),
        suffix: blockText.slice(start + text.length, start + text.length + 32),
        start_offset: start,
        end_offset: start + text.length,
      },
    });
  };

  const addHighlight = async () => {
    if (!selected || !selection) return;
    await createWikiNote({ page_id: selected.id, note_type: 'highlight', anchor: selection.anchor, color: 'yellow' });
    setSelection(undefined);
    window.getSelection()?.removeAllRanges();
    await loadNotes();
  };

  const addComment = async () => {
    if (!selected || !selection || !commentDraft.trim()) return;
    await createWikiNote({ page_id: selected.id, note_type: 'comment', anchor: selection.anchor, content: commentDraft.trim() });
    setCommentOpen(false); setCommentDraft(''); setSelection(undefined);
    await loadNotes();
  };

  const askAi = () => {
    if (!selected || !selection) return;
    setChatInput(`请结合 Wiki 页面《${selected.title}》（page_id: ${selected.id}）回答以下选中文本相关问题：\n\n${selection.text}`);
    navigate('/knowledge/chat');
  };

  const noteWorkbar = (
    <div className="wiki-workbar">
      <Tabs size="small" items={[
        { key: 'notes', label: '笔记', children: (
          <div className="wiki-notes-pane">
            <div className="wiki-page-note-editor">
              <div><Typography.Text strong>页面笔记</Typography.Text><Typography.Text type="secondary">{noteDirty ? '保存中…' : '已保存'}</Typography.Text></div>
              <Segmented size="small" value={pageNoteVisibility} options={[{ label: '私有', value: 'private' }, { label: '公开', value: 'public' }]} onChange={(value) => { setPageNoteVisibility(value as any); setNoteDirty(true); }} />
              <Input.TextArea rows={5} value={pageNoteContent} placeholder="记录对整页内容的理解" onChange={(event) => { setPageNoteContent(event.target.value); setNoteDirty(true); }} />
            </div>
            <List
              dataSource={notes.filter((note) => note.note_type !== 'page')}
              locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="选择正文可添加高亮或批注" /> }}
              renderItem={(note) => (
                <List.Item actions={note.user_id === user?.id ? [<Button key="delete" type="text" danger icon={<DeleteOutlined />} aria-label="删除笔记" onClick={async () => { await deleteWikiNote(note.id); await loadNotes(); }} />] : undefined}>
                  <List.Item.Meta
                    title={<Space><Tag>{note.note_type === 'highlight' ? '高亮' : '批注'}</Tag><Tag color={note.anchor_status === 'orphaned' ? 'error' : undefined}>{note.anchor_status}</Tag></Space>}
                    description={<><Typography.Paragraph ellipsis={{ rows: 3 }}>{note.content || note.anchor?.exact_quote}</Typography.Paragraph><Typography.Text type="secondary">{note.author.full_name || note.author.username}</Typography.Text></>}
                  />
                </List.Item>
              )}
            />
          </div>
        )},
        { key: 'feedback', label: '评价', children: selected ? <EvaluationPanel targetType="wiki_page" targetKey={String(selected.id)} /> : null },
      ]} />
    </div>
  );

  return (
    <div className={`wiki-reader-workspace${workbarOpen && !narrow ? ' has-workbar' : ''}`}>
      <aside className="wiki-page-browser">
        <div className="wiki-reader-heading"><Typography.Text strong>页面目录</Typography.Text><Typography.Text type="secondary">{pages.length} 页</Typography.Text></div>
        <Input.Search allowClear value={keyword} placeholder="搜索页面" onChange={(event) => setKeyword(event.target.value)} onSearch={loadPages} />
        <Select allowClear value={pageType} placeholder="全部类型" onChange={setPageType} options={['source', 'entity', 'concept', 'comparison', 'index', 'log'].map((value) => ({ value, label: value }))} />
        <List dataSource={pages} locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无 Wiki 页面" /> }} renderItem={(page) => (
          <List.Item className={selected?.id === page.id ? 'is-selected' : ''} onClick={() => choosePage(page)}>
            <ReadOutlined /><div><Typography.Text ellipsis title={page.title}>{page.title}</Typography.Text><Typography.Text type="secondary">{page.type}</Typography.Text></div>
          </List.Item>
        )} />
      </aside>

      <main className="wiki-reading-pane">
        {!selected ? <Empty description="从左侧选择 Wiki 页面" /> : (
          <>
            <header className="wiki-reading-header">
              <div><Typography.Title level={3}>{selected.title}</Typography.Title><Space wrap>{selected.tags?.map((tag) => <Tag key={tag}>{tag}</Tag>)}</Space></div>
              <Space><Typography.Text type="secondary">{summary?.average_rating ? `${summary.average_rating.toFixed(1)} 分 · ${summary.total} 条评价` : '暂无评分'}</Typography.Text>{(!workbarOpen || narrow) && <Button icon={<EditOutlined />} onClick={() => setWorkbarOpen(true)}>笔记与评价</Button>}</Space>
            </header>
            <article ref={contentRef} className="wiki-reading-content markdown-body" onMouseUp={captureSelection}>
              <ReactMarkdown components={markdownComponents}>{selected.content || '（无内容）'}</ReactMarkdown>
            </article>
          </>
        )}
      </main>

      {!narrow && workbarOpen && noteWorkbar}
      <Drawer title="笔记与评价" width="min(420px, 92vw)" open={narrow && workbarOpen && !!selected} onClose={() => setWorkbarOpen(false)} styles={{ body: { padding: 12 } }}>{noteWorkbar}</Drawer>

      {selection && <div className="wiki-selection-toolbar" style={{ left: selection.x, top: selection.y }}>
        <Tooltip title="高亮"><Button aria-label="高亮" icon={<HighlightOutlined />} onClick={addHighlight} /></Tooltip>
        <Tooltip title="批注"><Button aria-label="批注" icon={<CommentOutlined />} onClick={() => setCommentOpen(true)} /></Tooltip>
        <Tooltip title="询问 AI"><Button aria-label="询问 AI" icon={<MessageOutlined />} onClick={askAi} /></Tooltip>
      </div>}
      <Modal title="添加批注" open={commentOpen} onOk={addComment} onCancel={() => setCommentOpen(false)} okButtonProps={{ disabled: !commentDraft.trim() }}>
        <Typography.Paragraph type="secondary" ellipsis={{ rows: 3 }}>{selection?.text}</Typography.Paragraph>
        <Input.TextArea autoFocus rows={5} value={commentDraft} onChange={(event) => setCommentDraft(event.target.value)} />
      </Modal>
    </div>
  );
}
