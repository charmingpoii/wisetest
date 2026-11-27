import { execFile } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';

const origin = 'http://127.0.0.1:8080';
const smokeScript = fileURLToPath(new URL('./mcp-smoke.mjs', import.meta.url));
const run = promisify(execFile);
const noInputs = { type: 'object', properties: {}, additionalProperties: false };
const tools = [
  { name: 'api_health', description: 'Check the local CC-TEST API health endpoint.', inputSchema: noInputs },
  { name: 'postman_connection', description: 'Check the configured Postman MCP connection through CC-TEST. Requires a CC-TEST administrator session token.', inputSchema: noInputs },
  { name: 'performance_smoke', description: 'Run the CC-TEST k6 smoke test against the local platform health endpoint. Requires a CC-TEST administrator session token.', inputSchema: noInputs },
  { name: 'performance_load', description: 'Run 2 virtual users and 20 requests against the fixed default platform target. P95 <= 1000 ms, no errors. Requires a platform administrator token.', inputSchema: noInputs },
  { name: 'ui_login_smoke', description: 'Open the local CC-TEST login page in an isolated browser and confirm Playwright MCP can read the page.', inputSchema: noInputs },
  { name: 'api_project_run', description: 'Queue the API test project, immutable version and environment pinned by the operator in CC_TEST_MCP_API_PROJECT_ID, CC_TEST_MCP_API_VERSION_ID and CC_TEST_MCP_API_ENVIRONMENT_ID. Runs within the platform sandbox.', inputSchema: noInputs, annotations: { readOnlyHint: false, destructiveHint: true, idempotentHint: false } },
  { name: 'api_project_status', description: 'Read the most recent API execution queued by this MCP process.', inputSchema: noInputs, annotations: { readOnlyHint: true } },
  { name: 'ui_script_run', description: 'Queue the approved UI script version and environment pinned in CC_TEST_MCP_UI_ASSET_ID, CC_TEST_MCP_UI_VERSION_ID and CC_TEST_MCP_UI_ENVIRONMENT_ID. The platform enforces approval and network restrictions.', inputSchema: noInputs, annotations: { readOnlyHint: false, destructiveHint: true, idempotentHint: false } },
  { name: 'ui_script_status', description: 'Read the most recent UI execution queued by this MCP process.', inputSchema: noInputs, annotations: { readOnlyHint: true } },
];
const recent = {};

function configuredId(name) {
  const value = process.env[name] || '';
  if (!/^[1-9][0-9]{0,8}$/.test(value)) throw new Error(`Set ${name} to an explicitly selected platform resource ID.`);
  return Number(value);
}

async function api(path, method = 'GET', payload, authenticated = method === 'POST') {
  const headers = {};
  if (authenticated) {
    const token = process.env.CC_TEST_MCP_ACCESS_TOKEN;
    if (!token) throw new Error('Set CC_TEST_MCP_ACCESS_TOKEN to use this platform administrator tool.');
    headers.authorization = `Bearer ${token}`;
  }
  if (payload) headers['content-type'] = 'application/json';
  const response = await fetch(origin + path, { method, headers, body: payload ? JSON.stringify(payload) : undefined, redirect: 'error', signal: AbortSignal.timeout(55_000) });
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `CC-TEST returned HTTP ${response.status}`);
  return authenticated ? body.data : body;
}

const server = new Server({ name: 'cc-test-automation', version: '1.0.0' }, { capabilities: { tools: {} } });
server.setRequestHandler(ListToolsRequestSchema, () => ({ tools }));
server.setRequestHandler(CallToolRequestSchema, async ({ params }) => {
  try {
    if (Object.keys(params.arguments || {}).length) throw new Error('This tool does not accept arguments.');
    let result;
    switch (params.name) {
      case 'api_health': result = await api('/api/health'); break;
      case 'postman_connection': result = await api('/api/automation-mcp/postman/check', 'POST'); break;
      case 'performance_smoke': result = await api('/api/automation-mcp/k6/health-smoke', 'POST'); break;
      case 'performance_load': result = await api('/api/automation-mcp/k6/load-check', 'POST', {}); break;
      case 'api_project_run': {
        const project = configuredId('CC_TEST_MCP_API_PROJECT_ID');
        const version = configuredId('CC_TEST_MCP_API_VERSION_ID');
        const environment = configuredId('CC_TEST_MCP_API_ENVIRONMENT_ID');
        result = await api(`/api/auto-test/projects/${project}/versions/${version}/executions`, 'POST', { environment_profile_id: environment, timeout_seconds: 120 });
        recent.api = { resource: project, execution: result.id };
        break;
      }
      case 'ui_script_run': {
        const asset = configuredId('CC_TEST_MCP_UI_ASSET_ID');
        const version = configuredId('CC_TEST_MCP_UI_VERSION_ID');
        const environment = configuredId('CC_TEST_MCP_UI_ENVIRONMENT_ID');
        result = await api(`/api/ui-test/script-assets/${asset}/versions/${version}/execution-tasks`, 'POST', { environment_profile_id: environment, timeout_seconds: 120, retries: 0 });
        recent.ui = { resource: asset, execution: result.id };
        break;
      }
      case 'api_project_status':
        if (!recent.api) throw new Error('No API execution has been queued by this MCP process.');
        result = await api(`/api/auto-test/projects/${recent.api.resource}/executions/${recent.api.execution}`, 'GET', undefined, true);
        break;
      case 'ui_script_status':
        if (!recent.ui) throw new Error('No UI execution has been queued by this MCP process.');
        result = await api(`/api/ui-test/script-assets/${recent.ui.resource}/execution-tasks/${recent.ui.execution}`, 'GET', undefined, true);
        break;
      case 'ui_login_smoke': {
        const env = { ...process.env };
        delete env.CC_TEST_MCP_ACCESS_TOKEN;
        const { stdout } = await run(process.execPath, [smokeScript, `${origin}/login`], { env, timeout: 20_000, maxBuffer: 65536 });
        result = JSON.parse(stdout);
        break;
      }
      default: throw new Error('Unknown CC-TEST tool.');
    }
    return { content: [{ type: 'text', text: JSON.stringify(result) }] };
  } catch (error) {
    const message = params.name === 'ui_login_smoke' && error.cmd ? 'Playwright smoke failed. Check the local browser installation.' : error.message;
    return { isError: true, content: [{ type: 'text', text: message }] };
  }
});
await server.connect(new StdioServerTransport());
