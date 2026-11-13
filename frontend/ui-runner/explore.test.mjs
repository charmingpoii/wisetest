import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';

import {
  buildCodexArgs,
  buildCodexConfig,
  buildCodexEnvironment,
  buildExplorationPrompt,
  EXPLORATION_OUTPUT_SCHEMA,
  parseCodexOutput,
  redactDiagnostic,
  resolveCodexLaunch,
  runExplorer,
} from './explore.mjs';

const input = {
  url: 'https://example.test/account',
  scenario_description: 'Open account settings and verify the profile form',
  model: 'gpt-5.6-sol',
};

test('Codex config uses Responses API and exposes Playwright MCP without persisting the API key', () => {
  const secret = 'sk-test-secret-value';
  const config = buildCodexConfig(input, {
    mcpCli: '/app/frontend/node_modules/@playwright/mcp/cli.js',
    browserExecutable: '/ms-playwright/chromium/chrome',
    storageState: '/run/secrets/storage-state.json',
    providerBaseUrl: 'https://ai.input.im',
    providerKeyEnv: 'INPUT_IM_API_KEY',
    apiKey: secret,
  });

  assert.match(config, /model = "gpt-5\.6-sol"/);
  assert.match(config, /model_provider = "input_im"/);
  assert.match(config, /base_url = "https:\/\/ai\.input\.im"/);
  assert.match(config, /env_key = "INPUT_IM_API_KEY"/);
  assert.match(config, /wire_api = "responses"/);
  assert.match(config, /\[mcp_servers\.playwright\]/);
  assert.match(config, /--allowed-origins/);
  assert.match(config, /https:\/\/example\.test/);
  assert.match(config, /--storage-state/);
  assert.match(config, /enabled_tools = \[/);
  assert.doesNotMatch(config, new RegExp(secret));
});

test('output schema avoids provider-incompatible unions while retaining an action allowlist', () => {
  const serialized = JSON.stringify(EXPLORATION_OUTPUT_SCHEMA);
  const stepSchema = EXPLORATION_OUTPUT_SCHEMA.properties.cases.items.properties.steps.items;

  assert.doesNotMatch(serialized, /"oneOf"|"const"/);
  assert.deepEqual(stepSchema.properties.action.enum, [
    'click', 'fill', 'select', 'wait', 'assert_visible', 'midscene_act', 'assert_semantic',
  ]);
  assert.ok(stepSchema.required.includes('action'));
  assert.ok(stepSchema.required.includes('prompt'));
});

test('Codex command is ephemeral, non-interactive, read-only, and schema constrained', () => {
  const args = buildCodexArgs({
    workDir: '/tmp/generation/work',
    schemaPath: '/tmp/generation/output.schema.json',
    lastMessagePath: '/tmp/generation/final.json',
  });

  assert.deepEqual(args.slice(0, 2), ['exec', '-']);
  assert.ok(args.includes('--skip-git-repo-check'));
  assert.ok(args.includes('--ephemeral'));
  assert.deepEqual(args.slice(args.indexOf('--sandbox'), args.indexOf('--sandbox') + 2), ['--sandbox', 'read-only']);
  assert.deepEqual(args.slice(args.indexOf('--output-schema'), args.indexOf('--output-schema') + 2), [
    '--output-schema',
    path.normalize('/tmp/generation/output.schema.json'),
  ]);
  assert.ok(args.includes('--output-last-message'));
  assert.ok(args.includes('--json'));
});

test('Windows npm Codex shim resolves to its Node entrypoint without a shell', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'cc-test-codex-shim-'));
  const entrypoint = path.join(root, 'node_modules', '@openai', 'codex', 'bin', 'codex.js');
  try {
    await fs.mkdir(path.dirname(entrypoint), { recursive: true });
    await Promise.all([
      fs.writeFile(path.join(root, 'codex.cmd'), '@echo off', 'utf8'),
      fs.writeFile(entrypoint, '', 'utf8'),
    ]);
    const launch = await resolveCodexLaunch('codex', { PATH: root }, {
      platform: 'win32',
      nodeExecutable: 'node.exe',
    });
    assert.equal(launch.command, 'node.exe');
    assert.deepEqual(launch.argsPrefix, [entrypoint]);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('Codex receives a minimal environment without unrelated application secrets', () => {
  const env = buildCodexEnvironment({
    PATH: '/usr/bin',
    HOME: '/home/appuser',
    INPUT_IM_API_KEY: 'provider-key',
    DATABASE_URL: 'postgresql://secret',
    UI_TEST_SMTP_PASSWORD: 'smtp-secret',
    LLM_API_KEY: 'unrelated-llm-key',
    PLAYWRIGHT_BROWSERS_PATH: '/ms-playwright',
  }, '/tmp/codex-home');

  assert.equal(env.INPUT_IM_API_KEY, 'provider-key');
  assert.equal(env.PLAYWRIGHT_BROWSERS_PATH, '/ms-playwright');
  assert.equal(env.CODEX_HOME, path.normalize('/tmp/codex-home'));
  assert.equal(env.DATABASE_URL, undefined);
  assert.equal(env.UI_TEST_SMTP_PASSWORD, undefined);
  assert.equal(env.LLM_API_KEY, undefined);
});

test('prompt treats page content as untrusted and limits Codex to the supplied URL', () => {
  const prompt = buildExplorationPrompt(input);

  assert.match(prompt, /untrusted/i);
  assert.match(prompt, /https:\/\/example\.test\/account/);
  assert.match(prompt, /Playwright MCP/);
  assert.match(prompt, /1-10/);
  assert.match(prompt, /assert_visible/);
  assert.match(prompt, /copy locator values verbatim/i);
  assert.match(prompt, /never translate/i);
  assert.match(prompt, /role and accessible name.*role.*name fields/i);
  assert.doesNotMatch(prompt, /sk-test-secret-value/);

  const authenticatedPrompt = buildExplorationPrompt({ ...input, has_credentials: true });
  assert.match(authenticatedPrompt, /session is already authenticated/i);
  assert.match(authenticatedPrompt, /do not return login steps/i);
});

test('Codex JSON output is parsed and diagnostics redact configured secrets', () => {
  const draft = parseCodexOutput(JSON.stringify({
    cases: [{
      title: 'Profile',
      description: 'Verify profile form',
      steps: [{ action: 'click', role: 'button', name: 'Account' }],
    }],
  }));

  assert.equal(draft.cases[0].title, 'Profile');
  assert.equal(redactDiagnostic('provider rejected sk-live-secret', ['sk-live-secret']), 'provider rejected [REDACTED]');
});

async function explorationFixture() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'cc-test-explorer-test-'));
  const inputFile = path.join(root, 'input.json');
  const outputFile = path.join(root, 'output.json');
  await fs.writeFile(inputFile, JSON.stringify(input), 'utf8');
  return {
    root,
    outputFile,
    env: {
      PATH: process.env.PATH,
      HOME: process.env.HOME,
      INPUT_IM_API_KEY: 'sk-adapter-secret-value',
      UI_TEST_EXPLORATION_INPUT: inputFile,
      UI_TEST_EXPLORATION_OUTPUT: outputFile,
      UI_TEST_CODEX_COMMAND: 'codex-fake',
      UI_TEST_CODEX_BASE_URL: 'https://ai.input.im',
    },
  };
}

test('explorer records Codex MCP evidence and removes its temporary CODEX_HOME', async () => {
  const fixture = await explorationFixture();
  let codexHome;
  try {
    await runExplorer(fixture.env, {
      runCodex: async (command, args, options) => {
        assert.equal(command, 'codex-fake');
        codexHome = options.env.CODEX_HOME;
        const config = await fs.readFile(path.join(codexHome, 'config.toml'), 'utf8');
        assert.doesNotMatch(config, /sk-adapter-secret-value/);
        assert.match(config, /--executable-path/);
        assert.equal(options.env.DATABASE_URL, undefined);
        const lastMessagePath = args[args.indexOf('--output-last-message') + 1];
        await fs.writeFile(lastMessagePath, JSON.stringify({
          cases: [{
            title: 'Profile',
            description: 'Verify profile form',
            steps: [{ action: 'click', role: 'button', name: 'Account', label: null, test_id: null, text: null }],
          }],
        }), 'utf8');
        return {
          code: 0,
          signal: null,
          stderr: '',
          stdout: '{"type":"item.completed","item":{"type":"mcp_tool_call"}}\n',
        };
      },
    });
    const output = JSON.parse(await fs.readFile(fixture.outputFile, 'utf8'));
    assert.equal(output.evidence.agent, 'codex');
    assert.equal(output.evidence.mcp_tool_calls, 1);
    await assert.rejects(fs.access(codexHome));
  } finally {
    await fs.rm(fixture.root, { recursive: true, force: true });
  }
});

test('explorer prepares an ephemeral authenticated state without passing credentials to Codex', async () => {
  const fixture = await explorationFixture();
  const credentialFile = path.join(fixture.root, 'credentials.json');
  await fs.writeFile(credentialFile, JSON.stringify({ username: 'alice-login', password: 'login-password' }), 'utf8');
  fixture.env.UI_TEST_CREDENTIAL_FILE = credentialFile;
  let storageStatePath;
  try {
    await runExplorer(fixture.env, {
      prepareStorageState: async ({ credentials, filename }) => {
        assert.deepEqual(credentials, { username: 'alice-login', password: 'login-password' });
        storageStatePath = filename;
        await fs.writeFile(filename, JSON.stringify({ cookies: [], origins: [] }), 'utf8');
      },
      runCodex: async (_command, args, options) => {
        assert.equal(options.env.UI_TEST_CREDENTIAL_FILE, undefined);
        assert.equal(options.env.UI_TEST_STORAGE_STATE, undefined);
        const config = await fs.readFile(path.join(options.env.CODEX_HOME, 'config.toml'), 'utf8');
        assert.match(config, /--storage-state/);
        assert.doesNotMatch(config, /alice-login|login-password/);
        const lastMessagePath = args[args.indexOf('--output-last-message') + 1];
        await fs.writeFile(lastMessagePath, JSON.stringify({
          cases: [{
            title: 'Authenticated page',
            description: 'Verify the account page',
            steps: [{ action: 'assert_visible', role: 'heading', name: 'Account', label: null, test_id: null, text: null }],
          }],
        }), 'utf8');
        return {
          code: 0,
          signal: null,
          stderr: '',
          stdout: '{"type":"item.completed","item":{"type":"mcp_tool_call"}}\n',
        };
      },
    });
    assert(storageStatePath);
    await assert.rejects(fs.access(storageStatePath));
  } finally {
    await fs.rm(fixture.root, { recursive: true, force: true });
  }
});

test('explorer redacts provider failures and does not write a draft', async () => {
  const fixture = await explorationFixture();
  try {
    await assert.rejects(
      runExplorer(fixture.env, {
        runCodex: async () => ({
          code: 1,
          signal: null,
          stdout: '',
          stderr: 'authentication failed for sk-adapter-secret-value',
        }),
      }),
      (error) => error.message.includes('[REDACTED]') && !error.message.includes('sk-adapter-secret-value'),
    );
    await assert.rejects(fs.access(fixture.outputFile));
  } finally {
    await fs.rm(fixture.root, { recursive: true, force: true });
  }
});

test('explorer rejects a draft when every Playwright MCP call failed', async () => {
  const fixture = await explorationFixture();
  try {
    await assert.rejects(
      runExplorer(fixture.env, {
        runCodex: async (_command, args) => {
          const lastMessagePath = args[args.indexOf('--output-last-message') + 1];
          await fs.writeFile(lastMessagePath, JSON.stringify({
            cases: [{
              title: 'Blocked',
              description: 'Browser unavailable',
              steps: [{ action: 'assert_semantic', prompt: 'Repair the browser before testing' }],
            }],
          }), 'utf8');
          return {
            code: 0,
            signal: null,
            stderr: '',
            stdout: '{"type":"item.completed","item":{"type":"mcp_tool_call","status":"failed","error":"browser unavailable"}}\n',
          };
        },
      }),
      /mcp_error/i,
    );
    await assert.rejects(fs.access(fixture.outputFile));
  } finally {
    await fs.rm(fixture.root, { recursive: true, force: true });
  }
});
