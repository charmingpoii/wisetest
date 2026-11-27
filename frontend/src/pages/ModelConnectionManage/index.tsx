import { useCallback, useEffect, useState } from 'react';
import { Alert, AutoComplete, Button, Card, Drawer, Form, Input, Select, Space, Switch, Table, Tag, Typography, message } from 'antd';
import type { TableColumnsType } from 'antd';
import { ApiOutlined, EditOutlined, PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import PageHeader from '@/components/PageHeader';
import { useAuthStore } from '@/stores/authStore';
import { checkModelConnection, createModelConnection, discoverProviderModels, listModelConnections, updateModelConnection } from '@/api/modelConnection';
import type { ModelConnection, ModelConnectionInput, ModelConnectionResponse } from '@/api/modelConnection';
import './index.css';

type ConnectionForm = ModelConnectionInput & { change_headers?: boolean };

export default function ModelConnectionManage() {
  const [items, setItems] = useState<ModelConnection[]>([]);
  const [defaultModel, setDefaultModel] = useState<ModelConnectionResponse['default']>();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<ModelConnection | null>(null);
  const [checking, setChecking] = useState<number | null>(null);
  const [discovering, setDiscovering] = useState(false);
  const [modelOptions, setModelOptions] = useState<string[]>([]);
  const [form] = Form.useForm<ConnectionForm>();
  const changeHeaders = Form.useWatch('change_headers', form);
  const isAdmin = useAuthStore((state) => state.user?.is_superuser);
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await listModelConnections();
      setItems(data.items);
      setDefaultModel(data.default);
    } catch { /* Request interceptor shows the error. */ }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  const edit = (item: ModelConnection | null) => {
    setEditing(item);
    setModelOptions([]);
    form.resetFields();
    form.setFieldsValue(item ? { ...item, api_key: '' } : {
      name: '', base_url: 'https://api.deepseek.com/v1', model: defaultModel?.model || '', protocol: 'chat_completions', api_key: '', shared: false, active: true,
    });
    setOpen(true);
  };
  const save = async ({ change_headers, request_headers, ...values }: ConnectionForm) => {
    setSaving(true);
    try {
      const payload = { ...values, request_headers: change_headers ? request_headers ?? [] : undefined };
      if (editing) await updateModelConnection(editing.id, payload);
      else await createModelConnection(payload);
      message.success('已保存，请检查连接后用于生成');
      setOpen(false);
      form.resetFields();
      await load();
    } catch { /* Request interceptor shows the error. */ }
    finally { setSaving(false); }
  };
  const discover = async () => {
    setDiscovering(true);
    setModelOptions([]);
    try {
      await form.validateFields(['base_url', 'api_key', ...(changeHeaders ? ['request_headers'] : [])], { recursive: true });
      const { base_url, api_key, request_headers } = form.getFieldsValue(true);
      const { models } = await discoverProviderModels({
        connection_id: editing?.id,
        base_url,
        api_key,
        request_headers: changeHeaders ? request_headers ?? [] : undefined,
      });
      setModelOptions(models);
      if (models.length) {
        const chosen = form.getFieldValue('model');
        if (!models.includes(chosen)) form.setFieldValue('model', models.length === 1 ? models[0] : '');
        message.success('已获取模型列表，可搜索选择');
      } else message.info('服务商未列出模型，请手动填写模型 ID');
    } catch { /* Form or request feedback is already visible. */ }
    finally { setDiscovering(false); }
  };
  const check = async (item: ModelConnection) => {
    setChecking(item.id);
    try {
      await checkModelConnection(item.id);
      message.success('连接和结构化输出检查通过');
      await load();
    } catch { /* Request interceptor shows the error. */ }
    finally { setChecking(null); }
  };
  const columns: TableColumnsType<ModelConnection> = [
    { title: '名称', dataIndex: 'name', render: (value: string, item) => <Space><Typography.Text strong>{value}</Typography.Text>{item.shared && <Tag color="blue">团队</Tag>}</Space> },
    { title: '模型 ID', dataIndex: 'model' },
    { title: '协议', dataIndex: 'protocol', render: (value) => value === 'responses' ? 'Responses' : 'Chat Completions' },
    { title: '接口地址', dataIndex: 'base_url', ellipsis: true },
    { title: '状态', render: (_, item) => !item.active ? <Tag>已停用</Tag> : item.verified ? <Tag color="success">可用于生成</Tag> : <Tag color="warning">待检查</Tag> },
    { title: '操作', render: (_, item) => item.editable ? <Space>
      <Button type="link" disabled={!item.active || checking !== null} loading={checking === item.id} onClick={() => void check(item)}>检查连接</Button>
      <Button type="link" icon={<EditOutlined />} onClick={() => edit(item)}>编辑</Button>
    </Space> : <Typography.Text type="secondary">由管理员维护</Typography.Text> },
  ];
  return <div className="model-connections-page">
    <PageHeader title="生成模型" subtitle="默认使用平台 DeepSeek，也可以接入自己的 OpenAI 兼容模型。" extra={<Space>
      <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>刷新</Button>
      <Button type="primary" icon={<PlusOutlined />} onClick={() => edit(null)}>添加模型</Button>
    </Space>} />
    <Alert showIcon type={defaultModel?.available === false ? 'warning' : 'info'}
      message={defaultModel ? `${defaultModel.name} · ${defaultModel.model}${defaultModel.available ? '' : '（尚未配置）'}` : '平台默认模型'}
      description="自定义密钥在服务端加密保存，不会回显。生成任务固定使用选定模型；修改连接后需重新检查。" />
    <Card title={<Space><ApiOutlined />我的模型与团队模型</Space>} style={{ marginTop: 16 }}>
      <Table<ModelConnection> rowKey="id" loading={loading} dataSource={items} columns={columns} scroll={{ x: 800 }} locale={{ emptyText: '暂无自定义模型，可以直接使用平台默认模型' }} />
    </Card>
    <Drawer title={editing ? '编辑模型连接' : '添加模型连接'} open={open} onClose={() => { if (!saving && !discovering) { setOpen(false); form.resetFields(); } }} width={520}
      footer={<Space><Button disabled={saving || discovering} onClick={() => { setOpen(false); form.resetFields(); }}>取消</Button><Button type="primary" disabled={discovering} loading={saving} onClick={() => form.submit()}>保存</Button></Space>}>
      <Form form={form} layout="vertical" onFinish={save}>
        <Form.Item name="name" label="连接名称" rules={[{ required: true, whitespace: true }]}><Input maxLength={100} placeholder="例如：我的 DeepSeek" /></Form.Item>
        <Form.Item name="base_url" label="接口基础地址" rules={[{ required: true, type: 'url' }]} extra="填写服务商提供的 HTTPS 基础地址。更换地址时请重新填写凭据。"><Input maxLength={500} onChange={() => setModelOptions([])} /></Form.Item>
        <Form.Item name="protocol" label="接口协议" rules={[{ required: true }]}><Select options={[{ value: 'chat_completions', label: 'Chat Completions' }, { value: 'responses', label: 'Responses' }]} /></Form.Item>
        <Form.Item name="api_key" label={editing ? '替换 API Key（留空保留）' : 'API Key'} rules={editing ? [] : [{ required: true, whitespace: true }]}><Input.Password autoComplete="new-password" maxLength={4096} /></Form.Item>
        <Form.Item name="change_headers" label={editing?.has_request_headers ? '替换或清空供应商请求头' : '添加供应商请求头'} valuePropName="checked" extra={editing?.has_request_headers ? '关闭时保留已有请求头。开启后留空会清空已保存的值。' : undefined}><Switch /></Form.Item>
        {changeHeaders && <Form.List name="request_headers">{(fields, { add, remove }) => <>
          {fields.map(({ key, name }) => <Space key={key} align="start">
            <Form.Item name={[name, 'name']} rules={[{ required: true, whitespace: true, message: '请填写请求头名称' }]}>
              <Input aria-label="请求头名称" placeholder="X- 请求头名称" maxLength={64} />
            </Form.Item>
            <Form.Item name={[name, 'value']} rules={[{ required: true, whitespace: true, message: '请填写请求头值' }]}>
              <Input.Password aria-label="请求头值" placeholder="请求头值" autoComplete="new-password" maxLength={2048} />
            </Form.Item>
            <Button onClick={() => remove(name)}>移除</Button>
          </Space>)}
          <Button size="small" disabled={fields.length >= 8} onClick={() => add()} style={{ marginBottom: 16 }}>添加请求头</Button>
        </>}</Form.List>}
        <Form.Item label="模型 ID" required htmlFor="generation-model-id">
          <Space.Compact block>
            <Form.Item name="model" noStyle rules={[{ required: true, whitespace: true, message: '请填写模型 ID' }]}>
              <AutoComplete id="generation-model-id" style={{ flex: 1 }} disabled={discovering}
                options={modelOptions.map((value) => ({ value }))} filterOption={(value, option) => (option?.value ?? '').toLowerCase().includes(value.toLowerCase())}>
                <Input maxLength={150} placeholder="输入或选择模型 ID" />
              </AutoComplete>
            </Form.Item>
            <Button loading={discovering} disabled={saving} onClick={() => void discover()}>获取模型列表</Button>
          </Space.Compact>
        </Form.Item>
        {isAdmin && <Form.Item name="shared" label="共享给团队" valuePropName="checked"><Switch /></Form.Item>}
        <Form.Item name="active" label="启用" valuePropName="checked"><Switch /></Form.Item>
        <Alert showIcon type="info" message="保存后需要检查连接" description="检查会发送一次小规模模型请求，验证认证和 JSON 输出支持，可能产生少量费用。通过检查不代表用例质量已经达标。" />
      </Form>
    </Drawer>
  </div>;
}
