import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Card, Drawer, Empty, Form, Input, Space, Table, Tag, Typography, message } from 'antd';
import { EditOutlined, PlusOutlined, ReloadOutlined, SettingOutlined } from '@ant-design/icons';

import { createUIEnvironment, listUIEnvironments, updateUIEnvironment, type UIEnvironmentProfile } from '@/api/uiTest';
import PageHeader from '@/components/PageHeader';

import './index.css';

type EnvironmentForm = {
  name: string;
  description?: string;
  allowed_hosts: string;
  variables: string;
  secrets: string;
};

const parseJsonObject = (value: string, label: string): Record<string, string> => {
  if (!value.trim()) return {};
  const parsed = JSON.parse(value);
  if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object') throw new Error(`${label}必须是 JSON 对象`);
  if (Object.values(parsed).some((item) => typeof item !== 'string')) throw new Error(`${label}的值必须是字符串`);
  return parsed;
};

export default function AutomationEnvironmentManage() {
  const [form] = Form.useForm<EnvironmentForm>();
  const [items, setItems] = useState<UIEnvironmentProfile[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState<UIEnvironmentProfile | null>(null);
  const [open, setOpen] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const response = await listUIEnvironments();
      setItems(response.items || []);
    } catch {
      setError('环境配置加载失败，请检查后端服务或权限。');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const openCreate = () => {
    setEditing(null);
    form.setFieldsValue({ name: '', description: '', allowed_hosts: '', variables: '{}', secrets: '{}' });
    setOpen(true);
  };

  const openEdit = (item: UIEnvironmentProfile) => {
    setEditing(item);
    form.setFieldsValue({
      name: item.name,
      description: item.description || '',
      allowed_hosts: (item.allowed_hosts || []).join('\n'),
      variables: JSON.stringify(item.variables || {}, null, 2),
      secrets: '{}',
    });
    setOpen(true);
  };

  const submit = async (values: EnvironmentForm) => {
    setSaving(true);
    try {
      const payload = {
        name: values.name.trim(),
        description: values.description?.trim(),
        allowed_hosts: values.allowed_hosts.split(/\r?\n|,/).map((item) => item.trim()).filter(Boolean),
        variables: parseJsonObject(values.variables, '变量'),
        secrets: parseJsonObject(values.secrets, '密钥'),
      };
      if (editing) await updateUIEnvironment(editing.id, payload);
      else await createUIEnvironment(payload);
      message.success(editing ? '环境已更新' : '环境已创建');
      setOpen(false);
      await load();
    } catch (err: any) {
      message.error(err?.message || '保存环境失败');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="automation-environments-page">
      <PageHeader title="环境配置" subtitle="统一管理接口与 UI 自动化执行所需的变量、密钥引用与允许访问域名" extra={<Space><Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>刷新</Button><Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>新建环境</Button></Space>} />
      <Alert type="info" showIcon message="密钥加密保存" description="密钥值加密保存，执行时注入；页面仅显示密钥名称。编辑时留空会保留原有密钥。" />
      <Card className="automation-environments-card" title={<Space><SettingOutlined />环境列表</Space>}>
        {error && <Alert className="automation-environments-error" type="warning" showIcon message={error} />}
        <Table
          rowKey="id"
          loading={loading}
          dataSource={items}
          locale={{ emptyText: <Empty description="暂无环境配置" /> }}
          columns={[
            { title: '环境名称', dataIndex: 'name', render: (value: string) => <Typography.Text strong>{value}</Typography.Text> },
            { title: '允许域名', dataIndex: 'allowed_hosts', render: (value: string[]) => value?.length ? <Space wrap>{value.map((host) => <Tag key={host}>{host}</Tag>)}</Space> : '-' },
            { title: '变量', dataIndex: 'variables', width: 100, render: (value: Record<string, string>) => Object.keys(value || {}).length },
            { title: '密钥引用', dataIndex: 'secret_names', width: 110, render: (value: string[]) => value?.length || 0 },
            { title: '修订', dataIndex: 'revision', width: 80, render: (value: number) => `r${value}` },
            { title: '操作', width: 100, render: (_: unknown, item: UIEnvironmentProfile) => <Button type="link" icon={<EditOutlined />} onClick={() => openEdit(item)}>编辑</Button> },
          ]}
          pagination={{ pageSize: 10 }}
          scroll={{ x: 760 }}
        />
      </Card>
      <Drawer title={editing ? '编辑环境' : '新建环境'} width={520} open={open} onClose={() => setOpen(false)} destroyOnClose footer={<Space><Button onClick={() => setOpen(false)}>取消</Button><Button type="primary" loading={saving} onClick={() => form.submit()}>保存</Button></Space>}>
        <Form form={form} layout="vertical" onFinish={submit}>
          <Form.Item name="name" label="环境名称" rules={[{ required: true, message: '请输入环境名称' }]}><Input placeholder="例如：测试环境" /></Form.Item>
          <Form.Item name="description" label="说明"><Input.TextArea rows={2} /></Form.Item>
          <Form.Item name="allowed_hosts" label="允许访问域名" rules={[{ required: true, whitespace: true, message: '请填写至少一个域名' }]} extra="每行一个域名，不含协议、端口或通配符"><Input.TextArea rows={3} placeholder="api.example.com" /></Form.Item>
          <Form.Item name="variables" label="变量 JSON"><Input.TextArea rows={6} className="automation-json-input" /></Form.Item>
          <Form.Item name="secrets" label="新增或替换密钥 JSON" extra="填写变量名与密钥值；空对象保留已有密钥，值不会回显"><Input.TextArea rows={5} autoComplete="off" className="automation-json-input" /></Form.Item>
        </Form>
      </Drawer>
    </div>
  );
}
