import { useState } from 'react';
import { Card, Form, Input, Button, message, Typography, Space } from 'antd';
import { useNavigate } from 'react-router-dom';
import { UserOutlined, LockOutlined } from '@ant-design/icons';
import { useAuthStore } from '@/stores/authStore';
import { login } from '@/api/auth';
import BrandLogo from '@/components/BrandLogo';

const { Title, Text } = Typography;

export default function LoginPage() {
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const { setAuth } = useAuthStore();

  const onFinish = async (values: { username: string; password: string }) => {
    setLoading(true);
    try {
      const res = await login(values);
      if (res.token && res.user) {
        setAuth(res.user, res.token);
        message.success('登录成功');
        navigate('/dashboard');
      }
    } catch (e) {
      // handled by interceptor
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-bg">
      <Card className="login-glass" style={{ width: 420 }}>
        <Space direction="vertical" align="center" style={{ width: '100%', marginBottom: 24 }}>
          <BrandLogo size={40} color="#2563eb" />
          <Title level={3} style={{ margin: '12px 0 0', color: '#1f2937' }}>
            智能测试平台
          </Title>
          <Text type="secondary">慧测中心 - 登录</Text>
        </Space>

        <Form name="login" onFinish={onFinish} autoComplete="off" size="large">
          <Form.Item
            name="username"
            rules={[{ required: true, message: '请输入用户名' }]}
          >
            <Input prefix={<UserOutlined />} placeholder="用户名" />
          </Form.Item>
          <Form.Item
            name="password"
            rules={[{ required: true, message: '请输入密码' }]}
          >
            <Input.Password prefix={<LockOutlined />} placeholder="密码" />
          </Form.Item>
          <Form.Item>
            <Button type="primary" htmlType="submit" block loading={loading} size="large">
              登录
            </Button>
          </Form.Item>
        </Form>

        <Text type="secondary" style={{ display: 'block', textAlign: 'center', fontSize: 12 }}>
          默认账号: admin / 密码: admin123
        </Text>
      </Card>
    </div>
  );
}
