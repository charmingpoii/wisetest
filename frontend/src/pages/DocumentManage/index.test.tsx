import { act, cleanup, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useAuthStore } from '@/stores/authStore';
import DocumentManage from './index';

const api = vi.hoisted(() => ({
  getDocuments: vi.fn(),
  uploadDocument: vi.fn(),
  deleteDocument: vi.fn(),
  reindexDocument: vi.fn(),
  updateDocumentCategory: vi.fn(),
  getCategoryTree: vi.fn(),
  createCategory: vi.fn(),
  updateCategory: vi.fn(),
  deleteCategory: vi.fn(),
  convertDocumentWiki: vi.fn(),
}));

vi.mock('@/api/document', () => api);

const document = {
  id: 1,
  original_name: 'queued.md',
  file_type: '.md',
  file_size: 100,
  chunk_count: 0,
  status: 'processing',
  wiki_status: 'pending',
};

describe('DocumentManage polling', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    useAuthStore.setState({
      user: { id: 1, username: 'admin', is_superuser: true } as never,
      permissions: ['document:view'],
    });
    api.getCategoryTree.mockResolvedValue([]);
    api.getDocuments
      .mockResolvedValueOnce({ total: 1, items: [document] })
      .mockResolvedValue({
        total: 1,
        items: [{ ...document, status: 'completed', wiki_status: 'completed' }],
      });
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it('silently refreshes active jobs and stops at terminal status', async () => {
    render(<DocumentManage />);
    await act(async () => Promise.resolve());
    expect(api.getDocuments).toHaveBeenCalledTimes(1);

    await act(async () => vi.advanceTimersByTimeAsync(3000));
    expect(api.getDocuments).toHaveBeenCalledTimes(2);

    await act(async () => vi.advanceTimersByTimeAsync(6000));
    expect(api.getDocuments).toHaveBeenCalledTimes(2);
  });
});
