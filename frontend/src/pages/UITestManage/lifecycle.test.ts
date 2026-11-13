import { describe, expect, it } from 'vitest';

import { behaviorChanged, partitionScenarioCases } from './lifecycle';

describe('UI test lifecycle helpers', () => {
  it('partitions current and historical scenario revisions', () => {
    const cases = [
      { id: 1, scenario_revision: 1 },
      { id: 2, scenario_revision: 2 },
      { id: 3, scenario_revision: 1 },
    ];

    expect(partitionScenarioCases(cases, 2)).toEqual({
      current: [{ id: 2, scenario_revision: 2 }],
      historical: [
        { id: 1, scenario_revision: 1 },
        { id: 3, scenario_revision: 1 },
      ],
    });
  });

  it('detects only URL and description changes as behavior changes', () => {
    const original = { url: 'https://example.com/v1', scenario_description: 'Checkout' };

    expect(behaviorChanged(original, { name: 'Renamed' })).toBe(false);
    expect(behaviorChanged(original, { url: 'https://example.com/v1', scenario_description: 'Checkout' })).toBe(false);
    expect(behaviorChanged(original, { url: 'https://example.com/v2' })).toBe(true);
    expect(behaviorChanged(original, { scenario_description: 'Login then checkout' })).toBe(true);
  });
});
