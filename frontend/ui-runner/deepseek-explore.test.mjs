import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  buildDeepSeekMessages,
  buildDeepSeekTools,
  buildPiTools,
  resolveBrowserExecutable,
  runDeepSeekToolLoop,
} from './deepseek-explore.mjs';

const input = {
  url: 'https://example.test/account',
  scenario_description: 'Open account settings and verify the profile form',
  model: 'deepseek-v4-pro',
};

test('DeepSeek exposes only allowed Playwright MCP tools and the finish contract', () => {
  const tools = buildDeepSeekTools([
    { name: 'browser_navigate', description: 'Navigate', inputSchema: { type: 'object', properties: { url: { type: 'string' } } } },
    { name: 'browser_evaluate', description: 'Run JavaScript', inputSchema: { type: 'object' } },
  ]);

  assert.deepEqual(tools.map((item) => item.function.name), ['browser_navigate', 'finish_ui_test_draft']);
  assert.equal(tools[1].function.parameters.additionalProperties, false);
});

test('DeepSeek prompt treats page content as untrusted and requires the finish tool', () => {
  const messages = buildDeepSeekMessages(input);

  assert.match(messages[0].content, /untrusted/i);
  assert.match(messages[0].content, /Playwright MCP/);
  assert.match(messages[0].content, /finish_ui_test_draft/);
});

test('Pi tools proxy the MCP allowlist and capture the validated finish payload', async () => {
  const requests = [];
  const client = { async callTool(request) { requests.push(request); return { content: [{ type: 'text', text: 'ok' }] }; } };
  const state = { draft: undefined, mcpToolCalls: 0, mcpToolErrors: 0, maxToolCalls: 3 };
  const tools = buildPiTools([
    { name: 'browser_snapshot', inputSchema: { type: 'object', properties: {} } },
    { name: 'browser_evaluate', inputSchema: { type: 'object', properties: {} } },
  ], client, state);

  assert.deepEqual(tools.map((tool) => tool.name), ['browser_snapshot', 'finish_ui_test_draft']);
  const snapshot = await tools[0].execute('call-1', {});
  assert.equal(snapshot.content[0].text.includes('ok'), true);
  assert.deepEqual(requests, [{ name: 'browser_snapshot', arguments: {} }]);
  await tools[1].execute('call-2', {
    cases: [{ title: 'Profile', description: 'Verify profile', steps: [{ action: 'assert_visible', role: 'heading', name: 'Account' }] }],
  });
  assert.equal(state.draft.cases[0].title, 'Profile');
  assert.equal(state.mcpToolCalls, 1);
});

test('Pi rejects a draft unless Playwright MCP produced successful evidence', async () => {
  const state = { draft: undefined, mcpToolCalls: 1, mcpToolErrors: 1, maxToolCalls: 3 };
  const tools = buildPiTools([], { async callTool() {} }, state);
  await assert.rejects(tools[0].execute('finish-1', { cases: [] }), /every Playwright MCP call failed/);
  assert.equal(state.draft, undefined);
});

test('browser discovery falls back to an installed system browser', async () => {
  const checked = [];
  const executable = await resolveBrowserExecutable({}, async (candidate) => {
    checked.push(candidate);
    if (!candidate.endsWith('msedge.exe')) throw new Error('missing');
  }, 'win32');
  assert.equal(executable.endsWith('msedge.exe'), true);
  assert.equal(checked.length >= 2, true);
});

test('browser discovery supports the container Chromium path', async () => {
  const executable = await resolveBrowserExecutable({}, async (candidate) => {
    if (candidate !== '/usr/bin/chromium') throw new Error('missing');
  }, 'linux');
  assert.equal(executable, '/usr/bin/chromium');
});

test('DeepSeek performs multiple MCP rounds and preserves reasoning content', async () => {
  const toolRequests = [];
  const observedMessages = [];
  const client = {
    async listTools() {
      return { tools: [{ name: 'browser_navigate', inputSchema: { type: 'object', properties: { url: { type: 'string' } } } }] };
    },
    async callTool(request) {
      toolRequests.push(request);
      return { content: [{ type: 'text', text: 'heading Account' }] };
    },
  };
  let turn = 0;
  const result = await runDeepSeekToolLoop({
    input, client, model: 'deepseek-v4-pro', maxRounds: 3,
    callModel: async ({ messages }) => {
      observedMessages.push(structuredClone(messages));
      turn += 1;
      if (turn === 1) return {
        reasoning_content: 'inspect first',
        tool_calls: [{ id: 'call-1', type: 'function', function: { name: 'browser_navigate', arguments: '{"url":"https://example.test/account"}' } }],
      };
      return {
        reasoning_content: 'draft ready',
        tool_calls: [{ id: 'call-2', type: 'function', function: {
          name: 'finish_ui_test_draft',
          arguments: JSON.stringify({ cases: [{ title: 'Profile', description: 'Verify profile', steps: [{ action: 'assert_visible', role: 'heading', name: 'Account' }] }] }),
        } }],
      };
    },
  });

  assert.equal(toolRequests.length, 1);
  assert.equal(observedMessages[1].at(-2).reasoning_content, 'inspect first');
  assert.equal(observedMessages[1].at(-1).role, 'tool');
  assert.equal(result.draft.cases[0].title, 'Profile');
  assert.equal(result.evidence.mcp_tool_calls, 1);
  assert.equal(result.evidence.tool_rounds, 2);
});

test('DeepSeek rejects unsupported tools and enforces the tool round limit', async () => {
  const client = { async listTools() { return { tools: [{ name: 'browser_navigate', inputSchema: { type: 'object' } }] }; }, async callTool() { return {}; } };
  await assert.rejects(runDeepSeekToolLoop({
    input, client, model: 'deepseek-v4-pro', maxRounds: 1,
    callModel: async () => ({ tool_calls: [{ id: 'x', function: { name: 'shell', arguments: '{}' } }] }),
  }), /unsupported tool/i);
  await assert.rejects(runDeepSeekToolLoop({
    input, client, model: 'deepseek-v4-pro', maxRounds: 1,
    callModel: async () => ({ tool_calls: [{ id: 'x', function: { name: 'browser_navigate', arguments: '{}' } }] }),
  }), /exceeded 1 tool rounds/i);
});
