import { beforeEach, describe, expect, it, vi } from 'vitest';

const request = vi.hoisted(() => ({
  put: vi.fn(),
}));

vi.mock('./request', () => ({ default: request }));

import { updateRuleTemplate } from './ruleTemplate';

describe('ruleTemplate API', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('submits the current public visibility and an empty description', async () => {
    request.put.mockResolvedValue({ id: 8 });

    await updateRuleTemplate(8, {
      visibility: 'public',
      description: null,
      content: '# Latest',
    });

    const formData = request.put.mock.calls[0][1] as FormData;
    expect(formData.get('visibility')).toBe('public');
    expect(formData.get('description')).toBe('');
    expect(formData.get('description')).not.toBe('null');
    expect(formData.get('content')).toBe('# Latest');
  });
});
