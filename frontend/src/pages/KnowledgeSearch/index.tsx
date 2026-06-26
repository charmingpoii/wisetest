import { useState } from 'react';
import { Input, Button, List, Card, Tag, Spin, Empty, Typography } from 'antd';
import { SearchOutlined, FileTextOutlined, ClearOutlined } from '@ant-design/icons';
import { searchKnowledge } from '@/api/rag';
import { useKnowledgeSearchStore } from '@/stores/knowledgeSearchStore';
import PageHeader from '@/components/PageHeader';

const { Text, Paragraph } = Typography;

function escapeRegex(str: string) {
  return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function extractKeywords(query: string): string[] {
  return query.split(/\s+/).filter((k) => k.trim().length >= 2);
}

function containsKeyword(text: string, keyword: string): boolean {
  const keywords = extractKeywords(keyword);
  if (keywords.length === 0) return true;
  const lowerText = text.toLowerCase();
  return keywords.some((k) => lowerText.includes(k.toLowerCase()));
}

function HighlightText({ text, keyword }: { text: string; keyword: string }) {
  if (!keyword.trim()) return <span>{text}</span>;
  const keywords = extractKeywords(keyword);
  if (keywords.length === 0) return <span>{text}</span>;
  const escaped = keywords.map(escapeRegex).join('|');
  const regex = new RegExp(`(${escaped})`, 'gi');
  const parts = text.split(regex);
  return (
    <span>
      {parts.map((part, i) =>
        regex.test(part) ? (
          <mark
            key={i}
            style={{
              background: 'var(--huitest-warning-light)',
              padding: '0 2px',
              borderRadius: 2,
              fontWeight: 600,
            }}
          >
            {part}
          </mark>
        ) : (
          <span key={i}>{part}</span>
        )
      )}
    </span>
  );
}

function RelevanceTag({ score }: { score: number }) {
  if (score >= 0.5) {
    return <Tag color="success">高相关 {(score * 100).toFixed(0)}%</Tag>;
  }
  if (score >= 0.25) {
    return <Tag color="processing">中相关 {(score * 100).toFixed(0)}%</Tag>;
  }
  if (score >= 0.1) {
    return <Tag color="warning">低相关 {(score * 100).toFixed(0)}%</Tag>;
  }
  return <Tag>相关度极低 {(score * 100).toFixed(1)}%</Tag>;
}

export default function KnowledgeSearch() {
  const store = useKnowledgeSearchStore();
  const [loading, setLoading] = useState(false);

  const handleSearch = async () => {
    if (!store.query.trim()) return;
    setLoading(true);
    try {
      const res = await searchKnowledge({ query: store.query, top_k: 20 });
      store.setResults(res.results || [], store.query.trim());
    } finally {
      setLoading(false);
    }
  };

  const filteredResults = store.results.filter((item) =>
    containsKeyword(item.content, store.currentQuery)
  );

  return (
    <div>
      <PageHeader title="智能检索" subtitle="基于知识库语义检索相关文档片段" />

      <Card style={{ marginBottom: 24 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <Input.Search
            placeholder="输入问题或关键词，检索平台知识..."
            enterButton={<Button type="primary" icon={<SearchOutlined />}>检索</Button>}
            size="large"
            value={store.query}
            onChange={(e) => store.setQuery(e.target.value)}
            onSearch={handleSearch}
            loading={loading}
            style={{ width: 500, maxWidth: '100%' }}
          />
          {store.searched && (
            <Button icon={<ClearOutlined />} onClick={() => store.clear()}>
              清空
            </Button>
          )}
        </div>
      </Card>

      {loading && (
        <div style={{ textAlign: 'center', padding: 40 }}>
          <Spin size="large" tip="正在检索..." />
        </div>
      )}

      {!loading && store.searched && filteredResults.length === 0 && (
        <Empty description="未找到包含关键词的相关结果" />
      )}

      {!loading && store.searched && filteredResults.length > 0 && (
        <>
          <Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
            您搜索的是：<Text strong>"{store.currentQuery}"</Text>，
            命中 {filteredResults.length} 条结果
            {store.results.length > filteredResults.length && (
              <Text type="secondary">（已过滤 {store.results.length - filteredResults.length} 条无关内容）</Text>
            )}
          </Text>
          <List
            dataSource={filteredResults}
            renderItem={(item, index) => (
              <List.Item>
                <Card style={{ width: '100%' }} bodyStyle={{ padding: 16 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8, flexWrap: 'wrap', gap: 8 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <FileTextOutlined style={{ color: 'var(--huitest-primary)' }} />
                      <Text strong>{item.document_name || '未知文档'}</Text>
                      {item.category_name && <Tag>{item.category_name}</Tag>}
                    </div>
                    <RelevanceTag score={item.score} />
                  </div>
                  <Paragraph
                    ellipsis={
                      index < 3
                        ? false
                        : { rows: 4, expandable: true, symbol: '展开' }
                    }
                    style={{
                      marginBottom: 0,
                      background: 'var(--huitest-bg)',
                      padding: 12,
                      borderRadius: 8,
                    }}
                  >
                    <HighlightText text={item.content} keyword={store.currentQuery} />
                  </Paragraph>
                </Card>
              </List.Item>
            )}
          />
        </>
      )}
    </div>
  );
}
