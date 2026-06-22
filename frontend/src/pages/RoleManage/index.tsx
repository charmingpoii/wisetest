import { useState, useEffect, useCallback } from 'react';
import {
  Table, Button, Modal, Form, Input, Tag, Space,
  Popconfirm, message, Card, Tree,
} from 'antd';
import {
  PlusOutlined, EditOutlined, DeleteOutlined, SafetyOutlined,
} from '@ant-design/icons';
import { useAuthStore } from '@/stores/authStore';
import {
  getRoles, createRole, updateRole, deleteRole,
  getPermissions, assignRolePermissions,
} from '@/api/role';

export default function RoleManage() {
  const [data, setData] = useState<any[]>([]);
  const [permissions, setPermissions] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalVisible, setModalVisible] = useState(false);
  const [permModalVisible, setPermModalVisible] = useState(false);
  const [editing, setEditing] = useState<any>(null);
  const [assigningRole, setAssigningRole] = useState<any>(null);
  const [form] = Form.useForm();
  const [selectedPermIds, setSelectedPermIds] = useState<number[]>([]);
  const { hasPermission } = useAuthStore();

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getRoles();
      setData(res.items || []);
    } finally {
      setLoading(false);
    }
  }, []);

  const fetchPermissions = async () => {
    const res = await getPermissions();
    setPermissions(res || []);
  };

  useEffect(() => {
    fetchData();
    fetchPermissions();
  }, [fetchData]);

  const handleAdd = () => {
    setEditing(null);
    form.resetFields();
    setModalVisible(true);
  };

  const handleEdit = (record: any) => {
    setEditing(record);
    form.setFieldsValue({
      name: record.name,
      description: record.description,
    });
    setModalVisible(true);
  };

  const handleDelete = async (id: number) => {
    try {
      await deleteRole(id);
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
        await updateRole(editing.id, values);
        message.success('更新成功');
      } else {
        await createRole(values);
        message.success('创建成功');
      }
      setModalVisible(false);
      fetchData();
    } catch (e: any) {
      message.error(e?.response?.data?.message || '操作失败');
    }
  };

  const handleAssignPermissions = (role: any) => {
    setAssigningRole(role);
    setSelectedPermIds(role.permissions?.map((p: any) => p.id) || []);
    setPermModalVisible(true);
  };

  const handleSavePermissions = async () => {
    if (!assigningRole) return;
    try {
      await assignRolePermissions(assigningRole.id, { permission_ids: selectedPermIds });
      message.success('权限分配成功');
      setPermModalVisible(false);
      fetchData();
    } catch {
      message.error('权限分配失败');
    }
  };

  // Group permissions by menu name
  const permTreeData = (() => {
    const menuMap = new Map<number, any>();
    const noMenu: any[] = [];
    permissions.forEach((p) => {
      if (p.menu_id && p.menu_name) {
        if (!menuMap.has(p.menu_id)) {
          menuMap.set(p.menu_id, {
            title: p.menu_name,
            value: `menu-${p.menu_id}`,
            key: `menu-${p.menu_id}`,
            children: [],
          });
        }
        menuMap.get(p.menu_id).children.push({
          title: p.name,
          value: p.id,
          key: p.id,
        });
      } else {
        noMenu.push({ title: `${p.name} (${p.code})`, value: p.id, key: p.id });
      }
    });
    const result = Array.from(menuMap.values());
    if (noMenu.length) {
      result.push({ title: '其他权限', value: 'other', key: 'other', children: noMenu });
    }
    return result;
  })();

  const columns = [
    { title: '角色名', dataIndex: 'name', key: 'name' },
    { title: '描述', dataIndex: 'description', key: 'description', ellipsis: true },
    {
      title: '系统角色',
      dataIndex: 'is_system',
      key: 'is_system',
      render: (v: boolean) => v && <Tag color="red">系统</Tag>,
    },
    {
      title: '权限数量',
      key: 'perm_count',
      render: (_: any, record: any) => record.permissions?.length || 0,
    },
    {
      title: '操作',
      key: 'action',
      render: (_: any, record: any) => (
        <Space>
          {hasPermission('role:update') && (
            <Button size="small" icon={<EditOutlined />} onClick={() => handleEdit(record)}>编辑</Button>
          )}
          {hasPermission('role:update') && (
            <Button size="small" icon={<SafetyOutlined />} onClick={() => handleAssignPermissions(record)}>权限</Button>
          )}
          {hasPermission('role:delete') && !record.is_system && (
            <Popconfirm title="确认删除?" onConfirm={() => handleDelete(record.id)}>
              <Button size="small" danger icon={<DeleteOutlined />}>删除</Button>
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ];

  return (
    <div>
      <h2 style={{ marginBottom: 16 }}>角色权限管理</h2>
      <Card style={{ marginBottom: 16 }}>
        <Space>
          {hasPermission('role:create') && (
            <Button type="primary" icon={<PlusOutlined />} onClick={handleAdd}>新建角色</Button>
          )}
        </Space>
      </Card>

      <Table rowKey="id" columns={columns} dataSource={data} loading={loading} />

      <Modal title={editing ? '编辑角色' : '新建角色'} open={modalVisible} onOk={handleSubmit} onCancel={() => setModalVisible(false)}>
        <Form form={form} layout="vertical">
          <Form.Item name="name" label="角色名" rules={[{ required: true }]} >
            <Input disabled={editing?.is_system} />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={`为 "${assigningRole?.name}" 分配权限`}
        open={permModalVisible}
        onOk={handleSavePermissions}
        onCancel={() => setPermModalVisible(false)}
        width={700}
      >
        <Tree
          checkable
          treeData={permTreeData}
          checkedKeys={selectedPermIds}
          onCheck={(checked) => {
            setSelectedPermIds(checked as number[]);
          }}
          defaultExpandAll
        />
      </Modal>
    </div>
  );
}
