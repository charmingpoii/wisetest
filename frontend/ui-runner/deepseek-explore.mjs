import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import { Type } from '@sinclair/typebox';
import {
  AuthStorage,
  ModelRegistry,
  SessionManager,
  createAgentSession,
} from '@mariozechner/pi-coding-agent';
import { chromium } from 'playwright';

import { prepareAuthenticatedStorageState, readCredentials } from './auth.mjs';
import {
  EXPLORATION_OUTPUT_SCHEMA,
  buildExplorationPrompt,
  parseCodexOutput,
  redactDiagnostic,
} from './explore.mjs';

// Pi owns the agent loop; the project LLM is registered as an in-memory provider.

const ALLOWED_MCP_TOOLS = new Set([
  'browser_navigate', 'browser_snapshot', 'browser_click', 'browser_type',
  'browser_fill_form', 'browser_select_option', 'browser_press_key',
  'browser_wait_for', 'browser_tabs', 'browser_take_screenshot', 'browser_hover',
]);

const WINDOWS_BROWSER_CANDIDATES = [
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
];

const LINUX_BROWSER_CANDIDATES = ['/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/google-chrome'];

const FINISH_TOOL = {
  type: 'function',
  function: {
    name: 'finish_ui_test_draft',
    description: 'Finish exploration and return the reviewable UI test cases as JSON.',
    parameters: {
      type: 'object',
      additionalProperties: false,
      required: ['cases'],
      properties: EXPLORATION_OUTPUT_SCHEMA.properties,
    },
  },
};

function toolSchema(tool) {
  return {
    type: 'function',
    function: {
      name: tool.name,
      description: tool.description || `Playwright MCP tool ${tool.name}`,
      parameters: tool.inputSchema || { type: 'object', properties: {} },
    },
  };
}

export function buildDeepSeekTools(mcpTools) {
  const tools = (mcpTools || [])
    .filter((tool) => ALLOWED_MCP_TOOLS.has(tool.name))
    .map(toolSchema);
  return [...tools, FINISH_TOOL];
}

export function buildDeepSeekMessages(input) {
  return [
    {
      role: 'system',
      content: `${buildExplorationPrompt(input)}\nUse the finish_ui_test_draft tool when the draft is complete. Do not answer with prose.`,
    },
    { role: 'user', content: 'Start by navigating to the supplied URL and inspect the page with Playwright MCP.' },
  ];
}

export async function runDeepSeekToolLoop({ input, client, callModel, model, baseUrl, apiKey, maxRounds = 30 }) {
  const listed = await client.listTools();
  const tools = buildDeepSeekTools(listed.tools);
  const messages = buildDeepSeekMessages(input);
  let mcpToolCalls = 0;
  let mcpToolErrors = 0;
  for (let round = 1; round <= maxRounds; round += 1) {
    const message = await callModel({ baseUrl, apiKey, model, messages, tools });
    messages.push({
      role: 'assistant',
      content: message.content || null,
      ...(message.reasoning_content ? { reasoning_content: message.reasoning_content } : {}),
      tool_calls: message.tool_calls || [],
    });
    const callsInMessage = message.tool_calls || [];
    if (!callsInMessage.length) throw new Error('invalid_agent_output: DeepSeek stopped without finishing the UI draft');
    for (const call of callsInMessage) {
      if (call.function?.name === FINISH_TOOL.function.name) {
        const draft = parseCodexOutput(call.function.arguments || '{}');
        return { draft, evidence: { agent: 'deepseek', model, mcp_tool_calls: mcpToolCalls, mcp_tool_errors: mcpToolErrors, tool_rounds: round } };
      }
      if (!ALLOWED_MCP_TOOLS.has(call.function?.name)) throw new Error(`mcp_error: unsupported tool ${call.function?.name}`);
      mcpToolCalls += 1;
      let result;
      try {
        result = await client.callTool({ name: call.function.name, arguments: JSON.parse(call.function.arguments || '{}') });
        if (result?.isError) mcpToolErrors += 1;
      } catch (error) {
        mcpToolErrors += 1;
        result = { isError: true, error: String(error?.message || error) };
      }
      messages.push({ role: 'tool', tool_call_id: call.id, content: safeMcpResult(result) });
    }
  }
  throw new Error(`agent_timeout: DeepSeek exceeded ${maxRounds} tool rounds`);
}

export function buildPiTools(mcpTools, client, state) {
  const tools = (mcpTools || [])
    .filter((tool) => ALLOWED_MCP_TOOLS.has(tool.name))
    .map((tool) => ({
      name: tool.name,
      label: tool.name,
      description: tool.description || `Playwright MCP tool ${tool.name}`,
      parameters: Type.Unsafe(tool.inputSchema || { type: 'object', properties: {} }),
      async execute(_toolCallId, params) {
        if (state.mcpToolCalls >= state.maxToolCalls) throw new Error(`agent_timeout: Pi exceeded ${state.maxToolCalls} MCP tool calls`);
        state.mcpToolCalls += 1;
        try {
          const result = await client.callTool({ name: tool.name, arguments: params });
          if (result?.isError) state.mcpToolErrors += 1;
          return { content: [{ type: 'text', text: safeMcpResult(result) }], details: {} };
        } catch (error) {
          state.mcpToolErrors += 1;
          throw error;
        }
      },
    }));
  tools.push({
    name: FINISH_TOOL.function.name,
    label: 'Finish UI test draft',
    description: FINISH_TOOL.function.description,
    parameters: Type.Unsafe(FINISH_TOOL.function.parameters),
    async execute(_toolCallId, params) {
      if (!state.mcpToolCalls) throw new Error('mcp_error: Pi did not call Playwright MCP');
      if (state.mcpToolErrors >= state.mcpToolCalls) {
        throw new Error('mcp_error: every Playwright MCP call failed');
      }
      state.draft = parseCodexOutput(JSON.stringify(params));
      return { content: [{ type: 'text', text: 'UI test draft accepted. Stop now.' }], details: {} };
    },
  });
  return tools;
}

export async function runPiAgentLoop({ input, client, model, baseUrl, apiKey, maxToolCalls = 30, tempRoot }) {
  const authStorage = AuthStorage.inMemory();
  authStorage.setRuntimeApiKey('project-llm', apiKey);
  const modelRegistry = ModelRegistry.inMemory(authStorage);
  modelRegistry.registerProvider('project-llm', {
    baseUrl,
    apiKey,
    api: 'openai-completions',
    models: [{
      id: model,
      name: model,
      reasoning: false,
      input: ['text'],
      cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
      contextWindow: 128000,
      maxTokens: 8192,
    }],
  });
  const selectedModel = modelRegistry.find('project-llm', model);
  if (!selectedModel) throw new Error(`model_provider_error: Pi could not register model ${model}`);
  const state = { draft: undefined, mcpToolCalls: 0, mcpToolErrors: 0, maxToolCalls, turns: 0 };
  const listed = await client.listTools();
  const customTools = buildPiTools(listed.tools, client, state);
  const { session } = await createAgentSession({
    cwd: tempRoot,
    agentDir: path.join(tempRoot, 'pi-home'),
    authStorage,
    modelRegistry,
    model: selectedModel,
    thinkingLevel: 'high',
    sessionManager: SessionManager.inMemory(tempRoot),
    tools: customTools.map((tool) => tool.name),
    customTools,
  });
  const unsubscribe = session.subscribe((event) => {
    if (event.type === 'turn_end') state.turns += 1;
  });
  try {
    const prompt = `${buildExplorationPrompt(input)}\nYou are running inside Pi Agent. Use finish_ui_test_draft exactly once when the draft is complete, then stop.`;
    await session.prompt(prompt, { expandPromptTemplates: false, source: 'rpc' });
    if (!state.draft) throw new Error('invalid_agent_output: Pi stopped without calling finish_ui_test_draft');
    return {
      draft: state.draft,
      evidence: {
        agent: 'pi',
        model,
        mcp_tool_calls: state.mcpToolCalls,
        mcp_tool_errors: state.mcpToolErrors,
        tool_rounds: state.turns,
      },
    };
  } finally {
    unsubscribe();
    session.dispose();
  }
}

async function callDeepSeek({ baseUrl, apiKey, model, messages, tools, fetchImpl = fetch }) {
  const response = await fetchImpl(`${baseUrl.replace(/\/$/, '')}/chat/completions`, {
    method: 'POST',
    headers: { authorization: `Bearer ${apiKey}`, 'content-type': 'application/json' },
    body: JSON.stringify({
      model,
      messages,
      tools,
      tool_choice: 'auto',
      thinking: { type: 'enabled' },
      reasoning_effort: 'high',
      max_tokens: 8192,
    }),
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(`DeepSeek request failed (${response.status}): ${payload?.error?.message || 'unknown error'}`);
  const message = payload?.choices?.[0]?.message;
  if (!message) throw new Error('DeepSeek response did not contain a message');
  return message;
}

function safeMcpResult(result) {
  return JSON.stringify(result?.content || result || {}).slice(-120000);
}

async function temporaryStorageState(input, env, tempRoot, browserExecutable) {
  if (!env.UI_TEST_CREDENTIAL_FILE) return undefined;
  const credentials = await readCredentials(env.UI_TEST_CREDENTIAL_FILE);
  const storageState = path.join(tempRoot, 'authenticated-state.json');
  await (prepareAuthenticatedStorageState)({
    credentials,
    filename: storageState,
    url: input.url,
    browserExecutable,
  });
  return storageState;
}

export async function resolveBrowserExecutable(env = {}, access = fs.access, platform = process.platform) {
  const candidates = [
    env.UI_TEST_BROWSER_EXECUTABLE,
    chromium.executablePath(),
    ...(platform === 'win32' ? WINDOWS_BROWSER_CANDIDATES : []),
    ...(platform === 'linux' ? LINUX_BROWSER_CANDIDATES : []),
  ].filter(Boolean);
  for (const candidate of [...new Set(candidates)]) {
    try {
      await access(candidate);
      return candidate;
    } catch {
      // Try the next locally available browser.
    }
  }
  throw new Error('browser_launch_error: no Playwright Chromium, Edge, or Chrome executable was found');
}

export async function runDeepSeekExplorer(env = process.env, options = {}) {
  const inputFile = env.UI_TEST_EXPLORATION_INPUT;
  const outputFile = env.UI_TEST_EXPLORATION_OUTPUT;
  const apiKey = env.DEEPSEEK_API_KEY || env.UI_TEST_AGENT_API_KEY;
  if (!inputFile || !outputFile) throw new Error('UI_TEST_EXPLORATION_INPUT and UI_TEST_EXPLORATION_OUTPUT are required');
  if (!apiKey) throw new Error('model_provider_error: DeepSeek API key is not configured');
  const input = JSON.parse(await fs.readFile(inputFile, 'utf8'));
  const runnerDir = path.dirname(fileURLToPath(import.meta.url));
  const frontendDir = path.resolve(runnerDir, '..');
  const mcpCli = path.join(frontendDir, 'node_modules', '@playwright', 'mcp', 'cli.js');
  const tempRoot = await fs.mkdtemp(path.join(os.tmpdir(), 'cc-test-deepseek-'));
  const browserExecutable = await resolveBrowserExecutable(env);
  const storageState = await temporaryStorageState(input, env, tempRoot, browserExecutable);
  const mcpArgs = [mcpCli, '--headless', '--isolated', '--image-responses', 'omit', '--block-service-workers', '--codegen', 'none', '--allowed-origins', new URL(input.url).origin, '--viewport-size', '1440x900'];
  mcpArgs.push('--executable-path', browserExecutable);
  if (storageState) mcpArgs.push('--storage-state', storageState);
  const transport = new StdioClientTransport({ command: process.execPath, args: mcpArgs, env: { PATH: env.PATH, PLAYWRIGHT_BROWSERS_PATH: env.PLAYWRIGHT_BROWSERS_PATH } });
  const client = options.client || new Client({ name: 'cc-test-deepseek-explorer', version: '1.0.0' }, { capabilities: {} });
  try {
    await client.connect(transport);
    const model = input.model || env.UI_TEST_AGENT_MODEL || 'deepseek-v4-pro';
    const result = await (options.runAgent || runPiAgentLoop)({
      input: { ...input, model },
      client,
      baseUrl: env.UI_TEST_AGENT_BASE_URL || 'https://api.deepseek.com',
      apiKey,
      model,
      maxToolCalls: Number(env.UI_TEST_AGENT_MAX_TOOL_ROUNDS || 30),
      tempRoot,
    });
    await fs.writeFile(outputFile, JSON.stringify({ ...result.draft, evidence: result.evidence }, null, 2), 'utf8');
  } catch (error) {
    throw new Error(redactDiagnostic(error?.message || error, [apiKey]));
  } finally {
    await client.close().catch(() => {});
    await fs.rm(tempRoot, { recursive: true, force: true });
  }
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) runDeepSeekExplorer().catch((error) => { process.stderr.write(`${error.stack || error}\n`); process.exitCode = 1; });
