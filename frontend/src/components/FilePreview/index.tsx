import { useEffect, useRef, useState } from 'react';
import { Alert, Button, Empty, Segmented, Skeleton, Spin, Typography, message } from 'antd';
import { DownloadOutlined, ReloadOutlined } from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import DOMPurify from 'dompurify';
import Editor, { loader } from '@monaco-editor/react';
import * as monaco from 'monaco-editor/esm/vs/editor/editor.api';
import EditorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker';
import { renderAsync } from 'docx-preview';
import {
  createDocumentPreviewArtifactSession,
  createDocumentPreviewSession,
  getDocumentPreview,
  getDocumentPreviewArtifact,
  getDocumentPreviewFile,
  requestDocumentPreviewConversion,
} from '@/api/document';
import PdfViewer from './PdfViewer';

import './index.css';

self.MonacoEnvironment = { getWorker: () => new EditorWorker() };
loader.config({ monaco });

interface FilePreviewProps {
  documentId: number;
  fileType: string;
  targetPage?: number;
  highlightText?: string;
  onTextSelection?: (text: string) => void;
}

interface PreviewData {
  preview_type: string;
  url?: string;
  html?: string;
  content?: string;
  message?: string;
  status?: string;
  artifact_url?: string;
}

const stableBlockId = (prefix: string, text: string, index = 0) => {
  let hash = 2166136261;
  for (let offset = 0; offset < text.length; offset += 1) {
    hash ^= text.charCodeAt(offset);
    hash = Math.imul(hash, 16777619);
  }
  return `${prefix}-${index}-${(hash >>> 0).toString(36)}`;
};

const markdownComponents = {
  p: ({ children, ...props }: any) => <p {...props} data-document-block-id={stableBlockId('md-p', String(children))}>{children}</p>,
  h1: ({ children, ...props }: any) => <h1 {...props} data-document-block-id={stableBlockId('md-h1', String(children))}>{children}</h1>,
  h2: ({ children, ...props }: any) => <h2 {...props} data-document-block-id={stableBlockId('md-h2', String(children))}>{children}</h2>,
  h3: ({ children, ...props }: any) => <h3 {...props} data-document-block-id={stableBlockId('md-h3', String(children))}>{children}</h3>,
  li: ({ children, ...props }: any) => <li {...props} data-document-block-id={stableBlockId('md-li', String(children))}>{children}</li>,
  blockquote: ({ children, ...props }: any) => <blockquote {...props} data-document-block-id={stableBlockId('md-quote', String(children))}>{children}</blockquote>,
};

function DocxViewer({ data, onFailure }: { data: ArrayBuffer; onFailure: (error: unknown) => void }) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [rendering, setRendering] = useState(true);

  useEffect(() => {
    let active = true;
    const root = rootRef.current;
    if (!root) return;
    root.innerHTML = '';
    setRendering(true);
    renderAsync(data.slice(0), root, undefined, {
      className: 'docx-preview-page',
      inWrapper: true,
      breakPages: true,
      ignoreWidth: false,
      ignoreHeight: false,
      ignoreFonts: false,
      useBase64URL: true,
    }).then(() => {
      root.querySelectorAll('p, h1, h2, h3, h4, li, table').forEach((element, index) => {
        (element as HTMLElement).dataset.documentBlockId = stableBlockId('docx', element.textContent || '', index);
      });
    }).catch((error) => {
      if (active) onFailure(error);
    }).finally(() => {
      if (active) setRendering(false);
    });
    return () => {
      active = false;
      root.innerHTML = '';
    };
  }, [data, onFailure]);

  return (
    <div className="file-preview-docx">
      {rendering && <div className="docx-rendering"><Spin /><Typography.Text type="secondary">正在还原 Word 排版</Typography.Text></div>}
      <div ref={rootRef} className="docx-render-root" />
    </div>
  );
}

export default function FilePreview({ documentId, fileType, targetPage, highlightText, onTextSelection }: FilePreviewProps) {
  const [loading, setLoading] = useState(false);
  const [preview, setPreview] = useState<PreviewData | null>(null);
  const [sourceBinary, setSourceBinary] = useState<ArrayBuffer | null>(null);
  const [artifactBinary, setArtifactBinary] = useState<ArrayBuffer | null>(null);
  const [mediaUrl, setMediaUrl] = useState<string>();
  const [markdownMode, setMarkdownMode] = useState<'preview' | 'source'>('preview');
  const [docxFallback, setDocxFallback] = useState(false);
  const [conversionError, setConversionError] = useState<string>();

  useEffect(() => {
    if (!documentId) return;
    let active = true;
    let objectUrl: string | undefined;
    const loadSource = async () => {
      setLoading(true);
      setPreview(null);
      setSourceBinary(null);
      setArtifactBinary(null);
      setMediaUrl(undefined);
      setDocxFallback(false);
      setConversionError(undefined);
      try {
        const metadata = await getDocumentPreview(documentId) as PreviewData;
        if (!active) return;
        setPreview(metadata);
        if (['pdf', 'docx', 'image', 'audio', 'video'].includes(metadata.preview_type)) {
          const session = await createDocumentPreviewSession(documentId);
          const blob = await getDocumentPreviewFile(documentId, session.token);
          if (!active) return;
          if (metadata.preview_type === 'pdf' || metadata.preview_type === 'docx') {
            setSourceBinary(await blob.arrayBuffer());
          } else {
            objectUrl = URL.createObjectURL(blob);
            setMediaUrl(objectUrl);
          }
        }
        if (metadata.preview_type === 'converted_pdf') {
          const session = await createDocumentPreviewArtifactSession(documentId);
          const blob = await getDocumentPreviewArtifact(documentId, session.token);
          if (active) setArtifactBinary(await blob.arrayBuffer());
        }
      } catch {
        if (active) message.error('获取文档预览失败');
      } finally {
        if (active) setLoading(false);
      }
    };
    loadSource();
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [documentId]);

  useEffect(() => {
    const needsConversion = preview?.preview_type === 'conversion' || docxFallback;
    if (!needsConversion || artifactBinary || conversionError) return;
    let active = true;
    let timer: number | undefined;
    let attempts = 0;

    const poll = async () => {
      try {
        if (attempts === 0) await requestDocumentPreviewConversion(documentId);
        attempts += 1;
        const metadata = await getDocumentPreview(documentId) as PreviewData;
        if (!active) return;
        setPreview(metadata);
        if (metadata.status === 'completed' && metadata.artifact_url) {
          const session = await createDocumentPreviewArtifactSession(documentId);
          const blob = await getDocumentPreviewArtifact(documentId, session.token);
          if (active) setArtifactBinary(await blob.arrayBuffer());
          return;
        }
        if (metadata.status === 'failed') {
          setConversionError(metadata.message || 'Office 文档转换失败');
          return;
        }
        if (attempts >= 120) {
          setConversionError('预览生成时间较长，请稍后重试');
          return;
        }
        timer = window.setTimeout(poll, 1500);
      } catch (error: any) {
        if (active) setConversionError(error?.message || 'Office 文档转换失败');
      }
    };
    poll();
    return () => {
      active = false;
      if (timer) window.clearTimeout(timer);
    };
  }, [artifactBinary, conversionError, documentId, docxFallback, preview?.preview_type]);

  const handleDownloadSource = async () => {
    try {
      const session = await createDocumentPreviewSession(documentId);
      const blob = await getDocumentPreviewFile(documentId, session.token);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `document-${documentId}${fileType || ''}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch {
      message.error('下载源文件失败');
    }
  };

  if (loading) return <Skeleton active paragraph={{ rows: 12 }} className="file-preview-loading" />;
  if (!preview) return <Empty description="暂无预览数据" />;
  if (artifactBinary) return <PdfViewer data={artifactBinary} targetPage={targetPage} highlightText={highlightText} />;
  if (preview.preview_type === 'pdf') return sourceBinary ? <PdfViewer data={sourceBinary} targetPage={targetPage} highlightText={highlightText} /> : <Skeleton active paragraph={{ rows: 12 }} className="file-preview-loading" />;
  if (preview.preview_type === 'docx' && sourceBinary && !docxFallback) {
    return <DocxViewer data={sourceBinary} onFailure={() => setDocxFallback(true)} />;
  }
  if (preview.preview_type === 'conversion' || docxFallback) {
    return (
      <div className="file-preview-empty">
        {conversionError ? (
          <>
            <Alert type="error" showIcon message="预览生成失败" description={conversionError} />
            <Button icon={<ReloadOutlined />} onClick={() => { setConversionError(undefined); setDocxFallback(true); }}>重试生成</Button>
          </>
        ) : (
          <><Spin /><Typography.Text type="secondary">正在生成兼容预览，文档可继续在后台处理</Typography.Text></>
        )}
      </div>
    );
  }
  if (preview.preview_type === 'image' && mediaUrl) return <div className="file-preview-image"><img src={mediaUrl} alt="文档图片预览" /></div>;
  if (preview.preview_type === 'audio' && mediaUrl) return <div className="file-preview-media"><audio src={mediaUrl} controls preload="metadata">浏览器不支持音频预览</audio></div>;
  if (preview.preview_type === 'video' && mediaUrl) return <div className="file-preview-media"><video src={mediaUrl} controls preload="metadata">浏览器不支持视频预览</video></div>;
  if (preview.preview_type === 'html') return <div className="file-preview-content doc-preview-html" dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(preview.html || '') }} />;
  if (preview.preview_type === 'markdown') {
    return (
      <div className="file-preview-markdown">
        <Segmented value={markdownMode} options={[{ label: '阅读', value: 'preview' }, { label: '源码', value: 'source' }]} onChange={(value) => setMarkdownMode(value as any)} />
        {markdownMode === 'preview'
          ? <div className="file-preview-content markdown-body"><ReactMarkdown components={markdownComponents}>{preview.content || ''}</ReactMarkdown></div>
          : <Editor height="100%" language="markdown" value={preview.content || ''} options={{ readOnly: true, minimap: { enabled: false }, wordWrap: 'on', scrollBeyondLastLine: false }} onMount={(editor) => editor.onDidChangeCursorSelection(({ selection }) => onTextSelection?.(editor.getModel()?.getValueInRange(selection) || ''))} />}
      </div>
    );
  }
  if (preview.preview_type === 'text') {
    return (
      <div className="file-preview-editor">
        <Editor
          height="100%"
          language="plaintext"
          value={preview.content || ''}
          options={{ readOnly: true, minimap: { enabled: false }, wordWrap: 'on', scrollBeyondLastLine: false, lineNumbers: 'on' }}
          onMount={(editor) => {
            editor.onDidChangeCursorSelection(({ selection }) => onTextSelection?.(editor.getModel()?.getValueInRange(selection) || ''));
            if (!highlightText) return;
            const model = editor.getModel();
            const match = model?.findMatches(highlightText.slice(0, 200), false, false, false, null, false)[0];
            if (match) {
              editor.deltaDecorations([], [{ range: match.range, options: { inlineClassName: 'monaco-chunk-highlight' } }]);
              editor.revealRangeInCenter(match.range);
            }
          }}
        />
      </div>
    );
  }
  return (
    <div className="file-preview-empty">
      <Alert type="info" showIcon message={preview.message || `暂不支持 ${fileType} 在线预览`} />
      <Button icon={<DownloadOutlined />} onClick={handleDownloadSource}>下载源文件</Button>
    </div>
  );
}
