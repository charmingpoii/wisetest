import { beforeEach, describe, expect, it } from 'vitest';

import { useAuthStore } from './authStore';

describe('authStore permissions', () => {
  beforeEach(() => {
    useAuthStore.setState({ user: null, token: null, permissions: [], isAuthenticated: false });
  });

  it('checks assigned permissions', () => {
    useAuthStore.getState().setPermissions(['document:view']);
    expect(useAuthStore.getState().hasPermission('document:view')).toBe(true);
    expect(useAuthStore.getState().hasPermission('document:update')).toBe(false);
  });

  it('allows a superuser without explicit permissions', () => {
    useAuthStore.setState({ user: { is_superuser: true } as never });
    expect(useAuthStore.getState().hasPermission('role:delete')).toBe(true);
  });
});
