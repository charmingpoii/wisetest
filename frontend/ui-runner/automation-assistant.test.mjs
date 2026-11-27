import assert from 'node:assert/strict';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';

async function connected(configuration, execute) {
  const env={...process.env};
  for(const key of Object.keys(env)) if(key.startsWith('CC_TEST_MCP_')) delete env[key];
  Object.assign(env, configuration);
  const transport=new StdioClientTransport({command:process.execPath,args:['--import',new URL('./fixtures/assistant-api.mjs',import.meta.url).href,fileURLToPath(new URL('./automation-assistant.mjs',import.meta.url))],env});
  const client=new Client({name:'assistant-tests',version:'1.0'});
  try{await client.connect(transport);await execute(client);}finally{await client.close();}
}
const parsed = result => JSON.parse(result.content[0].text);

test('unconfigured executions and caller overrides are rejected',async()=>{
 await connected({},async client=>{
  const {tools}=await client.listTools();assert.equal(tools.length,9);
  for(const name of ['api_project_run','ui_script_run','api_project_status','ui_script_status']) {
   assert.equal((await client.callTool({name})).isError,true);
  }
  assert.equal((await client.callTool({name:'api_project_run',arguments:{project_id:99}})).isError,true);
 });
});

test('pinned versions enqueue through platform and status is scoped to returned executions',async()=>{
 await connected({CC_TEST_MCP_ACCESS_TOKEN:'test-only-token',CC_TEST_MCP_API_PROJECT_ID:'12',CC_TEST_MCP_API_VERSION_ID:'13',CC_TEST_MCP_API_ENVIRONMENT_ID:'14',CC_TEST_MCP_UI_ASSET_ID:'20',CC_TEST_MCP_UI_VERSION_ID:'21',CC_TEST_MCP_UI_ENVIRONMENT_ID:'22'},async client=>{
  const api=parsed(await client.callTool({name:'api_project_run'}));
  assert.equal(api.path,'/api/auto-test/projects/12/versions/13/executions');
  assert.deepEqual(api.parameters,{environment_profile_id:14,timeout_seconds:120});
  assert.equal(parsed(await client.callTool({name:'api_project_status'})).path,'/api/auto-test/projects/12/executions/7');
  const ui=parsed(await client.callTool({name:'ui_script_run'}));
  assert.equal(ui.path,'/api/ui-test/script-assets/20/versions/21/execution-tasks');
  assert.deepEqual(ui.parameters,{environment_profile_id:22,timeout_seconds:120,retries:0});
  assert.equal(parsed(await client.callTool({name:'ui_script_status'})).path,'/api/ui-test/script-assets/20/execution-tasks/7');
 });
});
