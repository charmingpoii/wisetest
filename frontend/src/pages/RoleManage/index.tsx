import { useState, useEffect, useCallback } from 'react';
import {
  Button, Modal, Form, Input, Tree, message,
} from 'antd';
import {
  PlusOutlined, EditOutlined, DeleteOutlined, SafetyOutlined,
} from '@ant-design/icons';
import { useAuthStore } from '@/stores/authStore';
import {
  getRoles, createRole, updateRole, deleteRole,
  getPermissions, assignRolePermissions,
} from '@/api/role';
import PageHeader from '@/components/PageHeader';
import DataTable from '@/components/DataTable';
import ActionButtonGroup from '@/components/ActionButtonGroup';
import StatusTag from '@/components/StatusTag';
import { confirmDiscardChanges, useUnsavedChanges } from '@/components/Workspace/context';

const systemMapping: Record<string, { text: string; color: string }> = {
  true: { text: '系统', color: 'processing' },
};

export default function RoleManage() {
  const [data, setData] = useState<any[]>([]);
  const [permissions, setPermissions] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalVisible, setModalVisible] = useState(false);
  const [permModalVisible, setPermModalVisible] = useState(false);
  const [editing, setEditing] = useState<any>(null);
  const [assigningRole, setAssigningRole] = useState<any>(null);
  const [form] = Form.useForm();
  const [selectedPermIds, setSelectedPermIds] = useState<(number | string)[]>([]);
  const [roleFormDirty, setRoleFormDirty] = useState(false);
  const [permissionDirty, setPermissionDirty] = useState(false);
  const { hasPermission } = useAuthStore();
  useUnsavedChanges((modalVisible && roleFormDirty) || (permModalVisible && permissionDirty));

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
    setRoleFormDirty(false);
    form.resetFields();
    setModalVisible(true);
  };

  const handleEdit = (record: any) => {
    setEditing(record);
    setRoleFormDirty(false);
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
      setRoleFormDirty(false);
      fetchData();
    } catch (e: any) {
      message.error(e?.response?.data?.message || '操作失败');
    }
  };

  const handleAssignPermissions = (role: any) => {
    setAssigningRole(role);
    setPermissionDirty(false);
    setSelectedPermIds(role.permissions?.map((p: any) => p.id) || []);
    setPermModalVisible(true);
  };

  const handleSavePermissions = async () => {
    if (!assigningRole) return;
    try {
      // Tree 的父节点（菜单分组）key 是字符串（如 menu-1），需要过滤掉，只保留真实权限 ID
      const permissionIds = selectedPermIds.filter((id) => typeof id === 'number') as number[];
      await assignRolePermissions(assigningRole.id, { permission_ids: permissionIds });
      message.success('权限分配成功');
      setPermModalVisible(false);
      setPermissionDirty(false);
      fetchData();
    } catch {
      message.error('权限分配失败');
    }
  };

  const requestCloseRoleModal = async () => {
    if (roleFormDirty && !(await confirmDiscardChanges('当前角色信息将被清空。'))) return;
    setModalVisible(false);
    setRoleFormDirty(false);
    form.resetFields();
  };

  const requestClosePermissionModal = async () => {
    if (permissionDirty && !(await confirmDiscardChanges('当前权限调整将被清空。'))) return;
    setPermModalVisible(false);
    setPermissionDirty(false);
  };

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
        menuMap.get(p.menu_id)!.children.push({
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
      render: (v: boolean) => (v ? <StatusTag status="true" mapping={systemMapping} /> : null),
    },
    {
      title: '权限数量',
      key: 'perm_count',
      render: (_: any, record: any) => record.permissions?.length || 0,
    },
    {
      title: '操作',
      key: 'action',
      width: 180,
      render: (_: any, record: any) => (
        <ActionButtonGroup
          actions={[
            hasPermission('role:update') && {
              key: 'edit',
              icon: <EditOutlined />,
              label: '编辑',
              onClick: () => handleEdit(record),
              disabled: record.is_system,
            },
          ].filter(Boolean) as any}
          moreActions={[
            hasPermission('role:update') && {
              key: 'perm',
              icon: <SafetyOutlined />,
              label: '权限',
              onClick: () => handleAssignPermissions(record),
            },
            hasPermission('role:delete') && !record.is_system && {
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
        title="角色权限管理"
        extra={
          hasPermission('role:create') && (
            <Button type="primary" icon={<PlusOutlined />} onClick={handleAdd}>
              新建角色
            </Button>
          )
        }
      />

      <DataTable rowKey="id" columns={columns} dataSource={data} loading={loading} />

      <Modal title={editing ? '编辑角色' : '新建角色'} open={modalVisible} onOk={handleSubmit} onCancel={requestCloseRoleModal}>
        <Form form={form} layout="vertical" onValuesChange={() => setRoleFormDirty(true)}>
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
        onCancel={requestClosePermissionModal}
        width={700}
      >
        <Tree
          checkable
          treeData={permTreeData}
          checkedKeys={selectedPermIds}
          onCheck={(checked) => {
            setSelectedPermIds(checked as (number | string)[]);
            setPermissionDirty(true);
          }}
          defaultExpandAll
        />
      </Modal>
    </div>
  );
}
