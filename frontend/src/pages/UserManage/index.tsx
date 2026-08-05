import { useState, useEffect, useCallback } from 'react';
import {
  Button, Modal, Form, Input, Select, Switch, Card, message,
} from 'antd';
import {
  PlusOutlined, EditOutlined, DeleteOutlined, SearchOutlined, EyeOutlined,
} from '@ant-design/icons';
import { useAuthStore } from '@/stores/authStore';
import { getUsers, createUser, updateUser, deleteUser } from '@/api/user';
import { getRoles } from '@/api/role';
import PageHeader from '@/components/PageHeader';
import DataTable from '@/components/DataTable';
import ActionButtonGroup from '@/components/ActionButtonGroup';
import { confirmDiscardChanges, useUnsavedChanges } from '@/components/Workspace/context';

export default function UserManage() {
  const [data, setData] = useState<any[]>([]);
  const [roles, setRoles] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalVisible, setModalVisible] = useState(false);
  const [editing, setEditing] = useState<any>(null);
  const [detailVisible, setDetailVisible] = useState(false);
  const [selectedUser, setSelectedUser] = useState<any>(null);
  const [form] = Form.useForm();
  const [keyword, setKeyword] = useState('');
  const [formDirty, setFormDirty] = useState(false);
  const { hasPermission } = useAuthStore();
  useUnsavedChanges(modalVisible && formDirty);

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getUsers({ keyword: keyword || undefined });
      setData(res.items || []);
    } finally {
      setLoading(false);
    }
  }, [keyword]);

  const fetchRoles = async () => {
    const res = await getRoles();
    setRoles(res.items || []);
  };

  useEffect(() => {
    fetchData();
    fetchRoles();
  }, [fetchData]);

  const handleAdd = () => {
    setEditing(null);
    setFormDirty(false);
    form.resetFields();
    setModalVisible(true);
  };

  const handleEdit = (record: any) => {
    setEditing(record);
    setFormDirty(false);
    form.setFieldsValue({
      ...record,
      password: undefined,
    });
    setModalVisible(true);
  };

  const handleView = (record: any) => {
    setSelectedUser(record);
    setDetailVisible(true);
  };

  const handleDelete = async (id: number) => {
    try {
      await deleteUser(id);
      message.success('删除成功');
      fetchData();
    } catch {
      message.error('删除失败');
    }
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    try {
      if (editing) {
        const payload = { ...values };
        if (!payload.password) delete payload.password;
        await updateUser(editing.id, payload);
        message.success('更新成功');
      } else {
        await createUser(values);
        message.success('创建成功');
      }
      setModalVisible(false);
      setFormDirty(false);
      fetchData();
    } catch (e: any) {
      message.error(e?.response?.data?.message || '操作失败');
    }
  };

  const requestCloseModal = async () => {
    if (formDirty && !(await confirmDiscardChanges('当前用户信息将被清空。'))) return;
    setModalVisible(false);
    setFormDirty(false);
    form.resetFields();
  };

  const columns = [
    { title: '用户名', dataIndex: 'username', key: 'username' },
    { title: '姓名', dataIndex: 'full_name', key: 'full_name' },
    { title: '邮箱', dataIndex: 'email', key: 'email' },
    {
      title: '角色',
      dataIndex: 'role',
      key: 'role',
      render: (role: any) => role?.name || '-',
    },
    {
      title: '状态',
      dataIndex: 'is_active',
      key: 'is_active',
      render: (v: boolean) => <Switch checked={v} disabled size="small" />,
    },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      key: 'created_at',
      render: (t: string) => (t ? new Date(t).toLocaleString() : '-'),
    },
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_: any, record: any) => (
        <ActionButtonGroup
          actions={[
            {
              key: 'view',
              icon: <EyeOutlined />,
              label: '查看',
              onClick: () => handleView(record),
            },
            hasPermission('user:update') && {
              key: 'edit',
              icon: <EditOutlined />,
              label: '编辑',
              onClick: () => handleEdit(record),
            },
          ].filter(Boolean) as any}
          moreActions={[
            hasPermission('user:delete') && {
              key: 'delete',
              icon: <DeleteOutlined />,
              label: '删除',
              danger: true,
              confirmTitle: '确认删除?',
              onClick: () => handleDelete(record.id),
            },
          ].filter(Boolean) as any}
        />
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        title="用户管理"
        extra={
          hasPermission('user:create') && (
            <Button type="primary" icon={<PlusOutlined />} onClick={handleAdd}>
              新建用户
            </Button>
          )
        }
      />

      <Card style={{ marginBottom: 16 }}>
        <Input.Search
          placeholder="搜索用户"
          allowClear
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          onSearch={fetchData}
          style={{ width: 300 }}
          prefix={<SearchOutlined />}
        />
      </Card>

      <DataTable rowKey="id" columns={columns} dataSource={data} loading={loading} pagination={{ pageSize: 10 }} />

      <Modal
        title={editing ? '编辑用户' : '新建用户'}
        open={modalVisible}
        onOk={handleSubmit}
        onCancel={requestCloseModal}
        destroyOnClose
      >
        <Form form={form} layout="vertical" onValuesChange={() => setFormDirty(true)}>
          <Form.Item
            name="username"
            label="用户名"
            rules={[
              { required: true, message: '请输入用户名' },
              { min: 3, max: 20, message: '用户名长度为 3-20 位' },
              { pattern: /^[a-zA-Z0-9]+$/, message: '用户名只能包含英文和数字' },
            ]}
          >
            <Input disabled={!!editing} />
          </Form.Item>
          <Form.Item name="full_name" label="姓名">
            <Input />
          </Form.Item>
          <Form.Item name="email" label="邮箱">
            <Input />
          </Form.Item>
          <Form.Item
            name="password"
            label={editing ? '密码 (留空则不修改)' : '密码'}
            rules={editing ? [] : [{ required: true }]}
          >
            <Input.Password />
          </Form.Item>
          <Form.Item name="role_id" label="角色">
            <Select
              placeholder="选择角色"
              allowClear
              options={roles.map((r) => ({ label: r.name, value: r.id }))}
            />
          </Form.Item>
          <Form.Item name="is_active" label="状态" valuePropName="checked" initialValue={true}>
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
      <Modal
        title="用户详情"
        open={detailVisible}
        onCancel={() => setDetailVisible(false)}
        footer={[
          <Button key="close" onClick={() => setDetailVisible(false)}>关闭</Button>,
        ]}
      >
        {selectedUser && (
          <Form layout="vertical">
            <Form.Item label="用户名">
              <Input value={selectedUser.username} readOnly />
            </Form.Item>
            <Form.Item label="姓名">
              <Input value={selectedUser.full_name || '-'} readOnly />
            </Form.Item>
            <Form.Item label="邮箱">
              <Input value={selectedUser.email || '-'} readOnly />
            </Form.Item>
            <Form.Item label="角色">
              <Input value={selectedUser.role?.name || '-'} readOnly />
            </Form.Item>
            <Form.Item label="状态">
              <Switch checked={selectedUser.is_active} disabled size="small" />
            </Form.Item>
            <Form.Item label="是否超级管理员">
              <Switch checked={selectedUser.is_superuser} disabled size="small" />
            </Form.Item>
            <Form.Item label="最后登录时间">
              <Input value={selectedUser.last_login ? new Date(selectedUser.last_login).toLocaleString() : '-'} readOnly />
            </Form.Item>
            <Form.Item label="创建时间">
              <Input value={selectedUser.created_at ? new Date(selectedUser.created_at).toLocaleString() : '-'} readOnly />
            </Form.Item>
          </Form>
        )}
      </Modal>
    </div>
  );
}
