import assert from 'node:assert/strict';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';

import { buildScreenshotOptions, executeManifest, resolveScreenshotTarget } from './runtime.mjs';

function fakePage() {
  const locator = {
    first() { return this; },
    async count() { return 1; },
    async click() { throw new Error('locator did not match'); },
    async fill() { throw new Error('field did not match'); },
    async selectOption() { throw new Error('select did not match'); },
  };
  return {
    getByText: () => locator,
    getByTestId: () => locator,
    getByLabel: () => locator,
    getByRole: () => locator,
    screenshot: async () => {},
  };
}

test('deterministic action failure records a successful Midscene healing', async () => {
  const previous = process.env.MIDSCENE_ENABLE;
  process.env.MIDSCENE_ENABLE = 'true';
  const prompts = [];
  try {
    const result = await executeManifest(
      fakePage(),
      { steps: [{ action: 'click', text: 'Checkout' }], checkpoints: [] },
      path.join(os.tmpdir(), 'cc-test-runtime-healing'),
      { midsceneFactory: async () => ({ aiAct: async (prompt) => prompts.push(prompt) }) },
    );
    assert.equal(result.healing.length, 1);
    assert.equal(result.healing[0].healed, true);
    assert.match(prompts[0], /Checkout/);
  } finally {
    if (previous === undefined) delete process.env.MIDSCENE_ENABLE;
    else process.env.MIDSCENE_ENABLE = previous;
  }
});

test('healing stays disabled when Midscene is disabled', async () => {
  const previous = process.env.MIDSCENE_ENABLE;
  process.env.MIDSCENE_ENABLE = 'false';
  let calls = 0;
  try {
    await assert.rejects(
      executeManifest(
        fakePage(),
        { steps: [{ action: 'click', text: 'Checkout' }], checkpoints: [] },
        path.join(os.tmpdir(), 'cc-test-runtime-disabled'),
        { midsceneFactory: async () => ({ aiAct: async () => { calls += 1; } }) },
      ),
      /locator did not match/,
    );
    assert.equal(calls, 0);
  } finally {
    if (previous === undefined) delete process.env.MIDSCENE_ENABLE;
    else process.env.MIDSCENE_ENABLE = previous;
  }
});

test('sensitive fill values are never sent to Midscene healing', async () => {
  const previous = process.env.MIDSCENE_ENABLE;
  process.env.MIDSCENE_ENABLE = 'true';
  let calls = 0;
  try {
    await assert.rejects(
      executeManifest(
        fakePage(),
        { steps: [{ action: 'fill', label: 'Password', value: 'top-secret' }], checkpoints: [] },
        path.join(os.tmpdir(), 'cc-test-runtime-sensitive'),
        { midsceneFactory: async () => ({ aiAct: async () => { calls += 1; } }) },
      ),
      /field did not match/,
    );
    assert.equal(calls, 0);
  } finally {
    if (previous === undefined) delete process.env.MIDSCENE_ENABLE;
    else process.env.MIDSCENE_ENABLE = previous;
  }
});

test('visible assertions use a deterministic Playwright locator without Midscene', async () => {
  const calls = [];
  const locator = {
    first() { return this; },
    async count() { return 1; },
    async waitFor(options) { calls.push({ waitFor: options }); },
  };
  const page = {
    getByRole(role, options) {
      calls.push({ role, options });
      return locator;
    },
    screenshot: async () => {},
  };

  await executeManifest(
    page,
    { steps: [{ action: 'assert_visible', role: 'textbox', name: 'Username' }], checkpoints: [] },
    path.join(os.tmpdir(), 'cc-test-runtime-visible'),
    { midsceneFactory: async () => { throw new Error('Midscene must not be used'); } },
  );

  assert.deepEqual(calls, [
    { role: 'textbox', options: { name: 'Username', exact: true } },
    { waitFor: { state: 'visible' } },
  ]);
});

test('role assertions tolerate only whitespace inserted between accessible-name characters', async () => {
  const names = [];
  const exactLocator = {
    first() { return this; },
    async count() { return 0; },
    async waitFor() { throw new Error('exact locator should not be awaited'); },
  };
  const whitespaceLocator = {
    first() { return this; },
    async count() { return 1; },
    async waitFor() {},
  };
  const page = {
    getByRole(_role, options) {
      names.push(options.name);
      return options.name instanceof RegExp ? whitespaceLocator : exactLocator;
    },
    screenshot: async () => {},
  };

  await executeManifest(
    page,
    { steps: [{ action: 'assert_visible', role: 'button', name: '登录' }], checkpoints: [] },
    path.join(os.tmpdir(), 'cc-test-runtime-role-whitespace'),
  );

  assert.equal(names[0], '登录');
  assert.equal(names[1].source, '^登\\s*录$');
});

test('fill actions support role and accessible-name locators', async () => {
  const calls = [];
  const locator = {
    first() { return this; },
    async count() { return 1; },
    async fill(value) { calls.push({ fill: value }); },
  };
  const page = {
    getByRole(role, options) {
      calls.push({ role, options });
      return locator;
    },
    screenshot: async () => {},
  };

  await executeManifest(
    page,
    { steps: [{ action: 'fill', role: 'textbox', name: 'Search', value: 'profile' }], checkpoints: [] },
    path.join(os.tmpdir(), 'cc-test-runtime-role-fill'),
  );

  assert.deepEqual(calls, [
    { role: 'textbox', options: { name: 'Search', exact: true } },
    { fill: 'profile' },
  ]);
});

test('role-only actions reject ambiguous controls instead of choosing the first match', async () => {
  const locator = {
    first() { return this; },
    async count() { return 2; },
    async fill() {},
  };
  const page = {
    getByRole() { return locator; },
    screenshot: async () => {},
  };

  await assert.rejects(
    executeManifest(
      page,
      { steps: [{ action: 'fill', role: 'textbox', value: 'lol' }], checkpoints: [] },
      path.join(os.tmpdir(), 'cc-test-runtime-ambiguous-role'),
    ),
    /exactly one control/i,
  );
});

test('screenshot options apply visual tolerance and dynamic-region masks', () => {
  const calls = [];
  const selectorMask = { kind: 'selector' };
  const roleMask = { kind: 'role' };
  const page = {
    locator(selector) {
      calls.push({ selector });
      return selectorMask;
    },
    getByRole(role, options) {
      calls.push({ role, options });
      return roleMask;
    },
  };

  const options = buildScreenshotOptions(page, {
    pixel_threshold: 1200,
    max_diff_pixel_ratio: 0.02,
    mask: [
      { selector: '#hot-search' },
      { role: 'region', name: 'Trending' },
    ],
  });

  assert.equal(options.fullPage, true);
  assert.equal(options.animations, 'disabled');
  assert.equal(options.maxDiffPixels, 1200);
  assert.equal(options.maxDiffPixelRatio, 0.02);
  assert.deepEqual(options.mask, [selectorMask, roleMask]);
  assert.deepEqual(calls, [
    { selector: '#hot-search' },
    { role: 'region', options: { name: 'Trending', exact: true } },
  ]);
});

test('screenshot options tolerate one percent of a dynamic full-page capture by default', () => {
  const options = buildScreenshotOptions({}, {});
  assert.equal(options.maxDiffPixelRatio, 0.01);
});

test('screenshot targets can isolate one uniquely observed control', async () => {
  const locator = {
    first() { return this; },
    async count() { return 1; },
  };
  const page = {
    getByRole(role, options) {
      assert.equal(role, 'textbox');
      assert.equal(options, undefined);
      return locator;
    },
  };

  const target = await resolveScreenshotTarget(page, { target: { role: 'textbox' } });
  const options = buildScreenshotOptions(page, {}, target);

  assert.equal(target, locator);
  assert.equal('fullPage' in options, false);
});

test('targeted visual assertions still emit a full-page evidence screenshot', async () => {
  const calls = [];
  const locator = {
    first() { return this; },
    async count() { return 1; },
    async waitFor() {},
    async screenshot(options) { calls.push({ kind: 'target', options }); },
  };
  const page = {
    getByRole() { return locator; },
    async screenshot(options) { calls.push({ kind: 'page', options }); },
  };

  await executeManifest(
    page,
    {
      steps: [{ action: 'assert_visible', role: 'textbox' }],
      checkpoints: [{ name: 'final-state', step_index: 0, target: { role: 'textbox' } }],
    },
    path.join(os.tmpdir(), 'cc-test-runtime-full-evidence'),
  );

  assert.equal(calls.filter((item) => item.kind === 'target').length, 1);
  assert.deepEqual(calls.filter((item) => item.kind === 'page')[0].options, {
    path: path.join(os.tmpdir(), 'cc-test-runtime-full-evidence', 'final-state-full.png'),
    fullPage: true,
    animations: 'disabled',
  });
});
