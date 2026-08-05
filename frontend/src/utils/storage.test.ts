import { describe, expect, it } from 'vitest';

import { storage } from './storage';

describe('storage', () => {
  it('round-trips typed values', () => {
    storage.set('value', { enabled: true });
    expect(storage.get<{ enabled: boolean }>('value')).toEqual({ enabled: true });
  });

  it('returns null for malformed JSON', () => {
    localStorage.setItem('value', '{');
    expect(storage.get('value')).toBeNull();
  });
});
