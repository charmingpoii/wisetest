import { useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Empty, Input, List, Rate, Space, Tag, Tooltip, Typography, message } from 'antd';
import { DislikeFilled, DislikeOutlined, LikeFilled, LikeOutlined, SaveOutlined } from '@ant-design/icons';
import {
  ContentEvaluation,
  EvaluationSummary,
  EvaluationTarget,
  createEvaluation,
  getEvaluations,
  getEvaluationSummary,
  updateEvaluation,
} from '@/api/feedback';
import { useAuthStore } from '@/stores/authStore';

import './index.css';

const QUICK_TAGS = ['准确', '有帮助', '缺少依据', '内容过时', '定位不准'];

interface EvaluationPanelProps {
  targetType: EvaluationTarget;
  targetKey: string;
  compact?: boolean;
  title?: string;
}

export default function EvaluationPanel({ targetType, targetKey, compact = false, title = '内容评价' }: EvaluationPanelProps) {
  const user = useAuthStore((state) => state.user);
  const [items, setItems] = useState<ContentEvaluation[]>([]);
  const [summary, setSummary] = useState<EvaluationSummary>();
  const [rating, setRating] = useState<number>();
  const [vote, setVote] = useState<-1 | 1>();
  const [tags, setTags] = useState<string[]>([]);
  const [comment, setComment] = useState('');
  const [saving, setSaving] = useState(false);

  const mine = useMemo(() => items.find((item) => item.user_id === user?.id), [items, user?.id]);

  const load = useCallback(async () => {
    if (!targetKey) return;
    const [list, stats] = await Promise.all([
      getEvaluations({ target_type: targetType, target_key: targetKey }),
      getEvaluationSummary({ target_type: targetType, target_key: targetKey }),
    ]);
    setItems(list.items);
    setSummary(stats);
  }, [targetKey, targetType]);

  useEffect(() => { load().catch(() => undefined); }, [load]);
  useEffect(() => {
    setRating(mine?.rating);
    setVote(mine?.vote);
    setTags(mine?.tags || []);
    setComment(mine?.comment || '');
  }, [mine?.id, mine?.rating, mine?.vote, mine?.tags, mine?.comment]);

  const persist = async (changes?: Partial<Pick<ContentEvaluation, 'rating' | 'vote' | 'tags' | 'comment'>>) => {
    setSaving(true);
    const payload = { rating, vote, tags, comment, ...changes };
    try {
      if (mine) await updateEvaluation(mine.id, payload);
      else await createEvaluation({ target_type: targetType, target_key: targetKey, ...payload });
      await load();
      if (!compact) message.success('评价已保存');
    } finally {
      setSaving(false);
    }
  };

  const selectVote = (next: -1 | 1) => {
    setVote(next);
    persist({ vote: next });
  };

  return (
    <section className={`evaluation-panel${compact ? ' is-compact' : ''}`}>
      <div className="evaluation-heading">
        <Typography.Text strong>{title}</Typography.Text>
        <Typography.Text type="secondary">
          {summary?.average_rating ? `${summary.average_rating.toFixed(1)} 分 · ` : ''}
          {summary?.total || 0} 条
        </Typography.Text>
      </div>
      <div className="evaluation-vote-row">
        <Space size={4}>
          <Tooltip title="有帮助">
            <Button
              aria-label="有帮助"
              type={vote === 1 ? 'primary' : 'text'}
              icon={vote === 1 ? <LikeFilled /> : <LikeOutlined />}
              loading={saving && vote === 1}
              onClick={() => selectVote(1)}
            >{summary?.up_count || 0}</Button>
          </Tooltip>
          <Tooltip title="没有帮助">
            <Button
              aria-label="没有帮助"
              danger={vote === -1}
              type={vote === -1 ? 'primary' : 'text'}
              icon={vote === -1 ? <DislikeFilled /> : <DislikeOutlined />}
              loading={saving && vote === -1}
              onClick={() => selectVote(-1)}
            >{summary?.down_count || 0}</Button>
          </Tooltip>
        </Space>
        {!compact && <Rate value={rating} onChange={setRating} />}
      </div>
      {!compact && (
        <>
          <div className="evaluation-tags">
            {QUICK_TAGS.map((tag) => (
              <Tag.CheckableTag
                key={tag}
                checked={tags.includes(tag)}
                onChange={(checked) => setTags((current) => checked ? [...current, tag] : current.filter((item) => item !== tag))}
              >{tag}</Tag.CheckableTag>
            ))}
          </div>
          <Input.TextArea value={comment} rows={3} maxLength={4000} showCount placeholder="补充公开评论" onChange={(event) => setComment(event.target.value)} />
          <Button className="evaluation-save" type="primary" icon={<SaveOutlined />} loading={saving} onClick={() => persist()}>保存评价</Button>
          <List
            className="evaluation-comments"
            size="small"
            dataSource={items.filter((item) => item.comment)}
            locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无公开评论" /> }}
            renderItem={(item) => (
              <List.Item>
                <List.Item.Meta
                  title={item.author.full_name || item.author.username || '用户'}
                  description={item.comment}
                />
              </List.Item>
            )}
          />
        </>
      )}
    </section>
  );
}
