import { describe, expect, it } from 'vitest';

import { extractPermissionCodes } from './permissions';

describe('extractPermissionCodes', () => {
  it('collects and deduplicates nested permissions', () => {
    const permissions = extractPermissionCodes([
      {
        id: 1,
        name: 'root',
        sort_order: 0,
        is_visible: true,
        permissions: [{ id: 1, code: 'dashboard:view', name: 'view', action: 'view' }],
        children: [{
          id: 2,
          name: 'child',
          sort_order: 0,
          is_visible: true,
          permissions: [
            { id: 2, code: 'document:view', name: 'view', action: 'view' },
            { id: 3, code: 'dashboard:view', name: 'view', action: 'view' },
          ],
        }],
      },
    ]);

    expect(permissions.sort()).toEqual(['dashboard:view', 'document:view']);
  });
});
