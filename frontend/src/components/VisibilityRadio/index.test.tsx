import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { Button, Form } from 'antd';
import { describe, expect, it, vi } from 'vitest';

import VisibilityRadio from './index';

describe('VisibilityRadio', () => {
  it('updates a controlled Ant Form field from private to public', async () => {
    const onFinish = vi.fn();
    render(
      <Form initialValues={{ visibility: 'private' }} onFinish={onFinish}>
        <Form.Item
          name="visibility"
          extra="公开资源所有用户可见可用"
        >
          <VisibilityRadio />
        </Form.Item>
        <Button htmlType="submit">保存</Button>
      </Form>
    );

    fireEvent.click(screen.getByRole('radio', { name: '公开' }));
    fireEvent.click(screen.getByRole('button', { name: /保\s*存/ }));

    await waitFor(() => expect(onFinish).toHaveBeenCalledWith({ visibility: 'public' }));
  });
});
