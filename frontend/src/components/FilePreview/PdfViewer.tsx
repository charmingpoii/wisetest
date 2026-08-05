import { useCallback, useEffect, useRef, useState } from 'react';
import { Button, Input, InputNumber, Space, Tooltip, Typography } from 'antd';
import {
  LeftOutlined,
  MinusOutlined,
  PlusOutlined,
  RightOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import { GlobalWorkerOptions, getDocument, Util } from 'pdfjs-dist';
import type { PDFDocumentProxy, PDFPageProxy } from 'pdfjs-dist';

import './pdf.css';

GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs',
  import.meta.url,
).toString();

interface PdfViewerProps {
  data: ArrayBuffer;
  targetPage?: number;
  highlightText?: string;
}

interface TextSpan {
  id: string;
  text: string;
  left: number;
  top: number;
  fontSize: number;
  fontFamily?: string;
  highlighted: boolean;
}

export default function PdfViewer({ data, targetPage, highlightText }: PdfViewerProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const renderTaskRef = useRef<any>(null);
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [page, setPage] = useState(1);
  const [scale, setScale] = useState(1.15);
  const [textSpans, setTextSpans] = useState<TextSpan[]>([]);
  const [query, setQuery] = useState('');
  const [matchPages, setMatchPages] = useState<number[]>([]);
  const [searching, setSearching] = useState(false);
  const [viewportSize, setViewportSize] = useState({ width: 0, height: 0 });

  useEffect(() => {
    let active = true;
    const task = getDocument({ data: data.slice(0) });
    task.promise.then((loaded) => {
      if (!active) return;
      setPdf(loaded);
      setPage(Math.min(Math.max(targetPage || 1, 1), loaded.numPages));
    });
    return () => {
      active = false;
      renderTaskRef.current?.cancel?.();
      task.destroy();
    };
  }, [data]);

  useEffect(() => {
    if (pdf && targetPage) {
      setPage(Math.min(Math.max(targetPage, 1), pdf.numPages));
    }
  }, [pdf, targetPage]);

  const renderPage = useCallback(async (document: PDFDocumentProxy, pageNumber: number) => {
    const pageProxy: PDFPageProxy = await document.getPage(pageNumber);
    const viewport = pageProxy.getViewport({ scale });
    const canvas = canvasRef.current;
    if (!canvas) return;
    const outputScale = window.devicePixelRatio || 1;
    canvas.width = Math.floor(viewport.width * outputScale);
    canvas.height = Math.floor(viewport.height * outputScale);
    canvas.style.width = `${viewport.width}px`;
    canvas.style.height = `${viewport.height}px`;
    setViewportSize({ width: viewport.width, height: viewport.height });
    renderTaskRef.current?.cancel?.();
    renderTaskRef.current = pageProxy.render({
      canvasContext: canvas.getContext('2d')!,
      viewport,
      transform: outputScale === 1 ? undefined : [outputScale, 0, 0, outputScale, 0, 0],
    });
    await renderTaskRef.current.promise;

    const textContent = await pageProxy.getTextContent();
    const terms = [query.trim(), highlightText?.trim()].filter(Boolean).map((item) => item!.toLowerCase());
    const spans = textContent.items.filter((item: any) => typeof item.str === 'string').map((item: any, index) => {
      const transform = Util.transform(viewport.transform, item.transform);
      const fontSize = Math.hypot(transform[2], transform[3]);
      const text = item.str as string;
      const normalized = text.toLowerCase();
      return {
        id: `${pageNumber}-${index}`,
        text,
        left: transform[4],
        top: transform[5] - fontSize,
        fontSize,
        fontFamily: textContent.styles[item.fontName]?.fontFamily,
        highlighted: terms.some((term) => normalized.includes(term) || (term.length > 24 && term.includes(normalized) && normalized.length > 4)),
      };
    });
    setTextSpans(spans);
  }, [highlightText, query, scale]);

  useEffect(() => {
    if (!pdf) return;
    renderPage(pdf, page).catch((error) => {
      if (error?.name !== 'RenderingCancelledException') console.error(error);
    });
  }, [page, pdf, renderPage]);

  const runSearch = async () => {
    const term = query.trim().toLowerCase();
    if (!pdf || !term) {
      setMatchPages([]);
      return;
    }
    setSearching(true);
    const matches: number[] = [];
    try {
      for (let number = 1; number <= pdf.numPages; number += 1) {
        const pageProxy = await pdf.getPage(number);
        const content = await pageProxy.getTextContent();
        const text = content.items.map((item: any) => item.str || '').join(' ').toLowerCase();
        if (text.includes(term)) matches.push(number);
      }
      setMatchPages(matches);
      if (matches.length) setPage(matches[0]);
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="pdf-viewer">
      <div className="pdf-toolbar">
        <Space size={4}>
          <Tooltip title="上一页"><Button aria-label="上一页" icon={<LeftOutlined />} disabled={page <= 1} onClick={() => setPage((value) => value - 1)} /></Tooltip>
          <InputNumber min={1} max={pdf?.numPages || 1} value={page} controls={false} onChange={(value) => value && setPage(value)} />
          <Typography.Text type="secondary">/ {pdf?.numPages || 0}</Typography.Text>
          <Tooltip title="下一页"><Button aria-label="下一页" icon={<RightOutlined />} disabled={!pdf || page >= pdf.numPages} onClick={() => setPage((value) => value + 1)} /></Tooltip>
        </Space>
        <Space size={4}>
          <Tooltip title="缩小"><Button aria-label="缩小" icon={<MinusOutlined />} onClick={() => setScale((value) => Math.max(0.5, value - 0.15))} /></Tooltip>
          <Typography.Text className="pdf-zoom-value">{Math.round(scale * 100)}%</Typography.Text>
          <Tooltip title="放大"><Button aria-label="放大" icon={<PlusOutlined />} onClick={() => setScale((value) => Math.min(3, value + 0.15))} /></Tooltip>
        </Space>
        <Input.Search
          className="pdf-search"
          allowClear
          value={query}
          loading={searching}
          prefix={<SearchOutlined />}
          placeholder="搜索 PDF"
          onChange={(event) => setQuery(event.target.value)}
          onSearch={runSearch}
        />
        {!!query && <Typography.Text type="secondary">{matchPages.length} 页命中</Typography.Text>}
      </div>
      <div className="pdf-scroll-region">
        <div className="pdf-page" style={{ width: viewportSize.width, height: viewportSize.height }}>
          <canvas ref={canvasRef} />
          <div className="pdf-text-layer" aria-label={`PDF 第 ${page} 页文本层`}>
            {textSpans.map((span) => (
              <span
                key={span.id}
                id={`pdf-text-${span.id}`}
                data-document-block-id={`pdf-text-${span.id}`}
                className={span.highlighted ? 'is-highlighted' : undefined}
                style={{
                  left: span.left,
                  top: span.top,
                  fontSize: span.fontSize,
                  fontFamily: span.fontFamily,
                }}
              >
                {span.text}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
