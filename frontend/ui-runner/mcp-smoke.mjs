import path from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

const url = process.argv[2] || 'http://127.0.0.1:5173';
const runnerDir = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(runnerDir, '..');
const cli = path.join(frontendDir, 'node_modules', '@playwright', 'mcp', 'cli.js');
const args = [cli, '--headless', '--isolated', '--image-responses', 'omit', '--allowed-origins', new URL(url).origin];
args.push('--executable-path', process.env.UI_TEST_BROWSER_EXECUTABLE || chromium.executablePath());

const transport = new StdioClientTransport({ command: process.execPath, args, cwd: frontendDir, env: process.env, stderr: 'pipe' });
const client = new Client({ name: 'cc-test-mcp-smoke', version: '1.0.0' });
try {
  await client.connect(transport);
  const { tools } = await client.listTools();
  if (!tools.some((tool) => tool.name === 'browser_navigate')) throw new Error('browser_navigate is unavailable');
  const navigated = await client.callTool({ name: 'browser_navigate', arguments: { url } });
  const text = (navigated.content || []).filter((item) => item.type === 'text').map((item) => item.text).join('\n');
  if (navigated.isError) throw new Error(`Playwright MCP navigation failed: ${text}`);
  if (!text.trim()) throw new Error('Playwright MCP returned an empty page snapshot');
  process.stdout.write(JSON.stringify({ tool_count: tools.length, snapshot_chars: text.length }));
} finally {
  await client.close().catch(() => {});
}
