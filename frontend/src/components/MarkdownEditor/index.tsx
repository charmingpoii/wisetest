import { useEffect, useState } from 'react';
import { Empty, Input, Segmented } from 'antd';
import { EditOutlined, EyeOutlined } from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';

interface MarkdownEditorProps {
  value?: string;
  onChange?: (value: string) => void;
  maxLength: number;
  placeholder?: string;
  minHeight?: number;
  defaultMode?: 'edit' | 'preview';
  readOnly?: boolean;
}

export default function MarkdownEditor({
  value = '',
  onChange,
  maxLength,
  placeholder,
  minHeight = 420,
  defaultMode = 'edit',
  readOnly = false,
}: MarkdownEditorProps) {
  const [mode, setMode] = useState<'edit' | 'preview'>(defaultMode);

  useEffect(() => {
    setMode(defaultMode);
  }, [defaultMode]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <Segmented
        value={mode}
        onChange={(next) => setMode(next as 'edit' | 'preview')}
        options={readOnly
          ? [{ label: '预览', value: 'preview', icon: <EyeOutlined /> }]
          : [
              { label: '编辑', value: 'edit', icon: <EditOutlined /> },
              { label: '预览', value: 'preview', icon: <EyeOutlined /> },
            ]}
      />
      {mode === 'edit' && !readOnly ? (
        <Input.TextArea
          aria-label="Markdown 内容"
          value={value}
          onChange={(event) => onChange?.(event.target.value)}
          placeholder={placeholder}
          maxLength={maxLength}
          showCount
          style={{
            minHeight,
            resize: 'vertical',
            fontFamily: "'SFMono-Regular', Consolas, 'Liberation Mono', monospace",
            lineHeight: 1.65,
          }}
        />
      ) : (
        <div
          className="markdown-body"
          style={{
            minHeight,
            overflow: 'auto',
            padding: 20,
            border: '1px solid var(--huitest-border)',
            borderRadius: 8,
            background: 'var(--huitest-surface)',
          }}
        >
          {value ? <ReactMarkdown>{value}</ReactMarkdown> : <Empty description="暂无内容" />}
        </div>
      )}
    </div>
  );
}
