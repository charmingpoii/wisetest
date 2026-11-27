import { useEffect, useState } from 'react';
import { Button, Select, Space, Typography } from 'antd';
import { useNavigate } from 'react-router-dom';
import { listModelConnections } from '@/api/modelConnection';
import type { ModelConnectionResponse } from '@/api/modelConnection';

export default function GenerationModelSelect({ value, onChange }: { value: number | null; onChange: (value: number | null) => void }) {
  const [data, setData] = useState<ModelConnectionResponse>();
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const navigate = useNavigate();
  useEffect(() => {
    let active = true;
    listModelConnections().then((result) => { if (active) setData(result); })
      .catch(() => { if (active) setFailed(true); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  return <Space direction="vertical" style={{ width: '100%' }}>
    <Select aria-label="生成模型" value={value ?? 'default'} loading={loading} disabled={loading || failed} onChange={(id) => onChange(id === 'default' ? null : Number(id))}
      options={[
        { value: 'default', label: data ? `${data.default.name} · ${data.default.model}` : '平台默认 DeepSeek', disabled: !data?.default.available },
        ...(data?.items || []).map((item) => ({ value: item.id, label: `${item.name} · ${item.model}${item.shared ? '（团队）' : ''}${!item.active ? '（停用）' : !item.verified ? '（待检查）' : ''}`, disabled: !item.active || !item.verified })),
      ]} />
    <Typography.Text type="secondary">{failed ? '模型列表加载失败，请关闭后重试。' : '本次解析、规划、生成和评审使用同一模型。'} <Button type="link" size="small" onClick={() => navigate('/settings/models')}>管理模型</Button></Typography.Text>
  </Space>;
}
