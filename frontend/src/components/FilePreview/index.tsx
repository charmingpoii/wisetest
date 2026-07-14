import { useEffect, useState } from 'react';
import { Spin, Empty, Button, message } from 'antd';
import ReactMarkdown from 'react-markdown';
import { getDocumentPreview, getDocumentPreviewFile } from '@/api/document';

interface FilePreviewProps {
  documentId: number;
  fileType: string;
}

interface PreviewData {
  preview_type: string;
  url?: string;
  html?: string;
  content?: string;
  message?: string;
}

export default function FilePreview({ documentId, fileType }: FilePreviewProps) {
  const [loading, setLoading] = useState(false);
  const [preview, setPreview] = useState<PreviewData | null>(null);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!documentId) {
      setPreview(null);
      setPdfBlobUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return null;
      });
      return;
    }

    let objectUrl: string | null = null;
    let revoked = false;

    const loadPreview = async () => {
      setLoading(true);
      setPreview(null);
      setPdfBlobUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return null;
      });

      try {
        const data: PreviewData = await getDocumentPreview(documentId);
        if (revoked) return;
        setPreview(data);

        if (data.preview_type === 'pdf') {
          const blob = await getDocumentPreviewFile(documentId);
          if (revoked) return;
          objectUrl = URL.createObjectURL(blob);
          setPdfBlobUrl(objectUrl);
        }
      } catch (e: any) {
        if (!revoked) {
          message.error('获取文档预览失败');
          setPreview(null);
        }
      } finally {
        if (!revoked) {
          setLoading(false);
        }
      }
    };

    loadPreview();

    return () => {
      revoked = true;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [documentId]);

  const handleDownloadSource = async () => {
    try {
      const blob = await getDocumentPreviewFile(documentId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `document-${documentId}${fileType || ''}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      message.error('下载源文件失败');
    }
  };

  const renderFallback = (description: React.ReactNode) => (
    <Empty
      description={(
        <div>
          {description}
          {preview?.url && (
            <Button
              type="primary"
              size="small"
              style={{ marginTop: 16 }}
              onClick={handleDownloadSource}
            >
              下载源文件
            </Button>
          )}
        </div>
      )}
    />
  );

  if (loading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 80 }}>
        <Spin size="large" />
      </div>
    );
  }

  if (!preview) {
    return <Empty description="暂无预览数据" />;
  }

  switch (preview.preview_type) {
    case 'pdf':
      if (!pdfBlobUrl) {
        return (
          <div style={{ display: 'flex', justifyContent: 'center', padding: 80 }}>
            <Spin size="large" tip="加载 PDF..." />
          </div>
        );
      }
      return (
        <div style={{ height: '100%', minHeight: 500 }}>
          <iframe
            src={pdfBlobUrl}
            title="PDF 预览"
            width="100%"
            height="100%"
            style={{ minHeight: 500, border: '1px solid #e2e8f0', borderRadius: 8 }}
          />
        </div>
      );

    case 'html':
      return (
        <div
          className="doc-preview-html"
          style={{
            padding: 24,
            background: '#fff',
            borderRadius: 8,
            border: '1px solid #e2e8f0',
            overflow: 'auto',
            maxHeight: '100%',
          }}
          // eslint-disable-next-line react/no-danger
          dangerouslySetInnerHTML={{ __html: preview.html || '' }}
        />
      );

    case 'markdown':
      return (
        <div
          className="markdown-body"
          style={{
            padding: 24,
            background: '#fff',
            borderRadius: 8,
            border: '1px solid #e2e8f0',
            overflow: 'auto',
            maxHeight: '100%',
          }}
        >
          <ReactMarkdown>{preview.content || ''}</ReactMarkdown>
        </div>
      );

    case 'text':
      return (
        <pre
          style={{
            padding: 24,
            background: '#f8fafc',
            borderRadius: 8,
            border: '1px solid #e2e8f0',
            overflow: 'auto',
            maxHeight: '100%',
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
          }}
        >
          {preview.content}
        </pre>
      );

    case 'unsupported':
    default:
      return renderFallback(
        <div>{preview.message || `暂不支持 ${fileType} 格式的在线预览`}</div>
      );
  }
}
