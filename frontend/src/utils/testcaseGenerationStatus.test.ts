import { describe, expect, it } from 'vitest';

import { canAccessGeneratedCases } from './testcaseGenerationStatus';

describe('canAccessGeneratedCases', () => {
  it('allows completed, partial, and cancelled generation results to be used', () => {
    expect(canAccessGeneratedCases('completed')).toBe(true);
    expect(canAccessGeneratedCases('partial_failed')).toBe(true);
    expect(canAccessGeneratedCases('cancelled')).toBe(true);
  });

  it('keeps non-terminal or failed generation results unavailable', () => {
    expect(canAccessGeneratedCases('pending')).toBe(false);
    expect(canAccessGeneratedCases('generating')).toBe(false);
    expect(canAccessGeneratedCases('failed')).toBe(false);
  });
});
