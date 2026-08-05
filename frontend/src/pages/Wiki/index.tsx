import DocumentPreviewWorkspace from '@/components/DocumentPreviewWorkspace';
import PageHeader from '@/components/PageHeader';

import './index.css';

export default function Wiki() {
  return (
    <div className="wiki-page">
      <PageHeader title="Wiki" subtitle="阅读原文档，并在原文上记录笔记、批注与评价" />
      <div className="wiki-document-workspace">
        <DocumentPreviewWorkspace />
      </div>
    </div>
  );
}
