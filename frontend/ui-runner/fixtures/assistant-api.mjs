// Controlled API stand-in for MCP protocol tests; never connects to a service.
globalThis.fetch = async (url, options) => {
  const parsed = new URL(url);
  if (parsed.origin !== 'http://127.0.0.1:8080') throw new Error('Unexpected target');
  if (!options.headers.authorization) return new Response(JSON.stringify({detail:'Unauthorized'}),{status:401});
  return new Response(JSON.stringify({data:{id:7,status:'queued',path:parsed.pathname,parameters:options.body ? JSON.parse(options.body) : null}}),{status:200});
};
