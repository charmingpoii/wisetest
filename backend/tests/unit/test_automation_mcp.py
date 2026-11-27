import json

import httpx

from app.services.automation_mcp import AutomationMCP


def test_postman_handshake_and_import_does_not_retain_workspace_secrets():
    uid = "111-5afeac9a-a5b3-49a0-9630-5ae528b96037"
    methods = []

    def upstream(request):
        assert request.headers["Authorization"] == "Bearer fixture-key"
        if request.method == "DELETE":
            assert request.headers["Mcp-Session-Id"] == "fixture-session"
            return httpx.Response(204)
        body = json.loads(request.content)
        methods.append(body["method"])
        if body["method"] == "initialize":
            return httpx.Response(200, headers={"Mcp-Session-Id": "fixture-session"}, json={
                "id": body["id"], "result": {"protocolVersion": "2025-03-26"},
            })
        assert request.headers["Mcp-Session-Id"] == "fixture-session"
        assert request.headers["MCP-Protocol-Version"] == "2025-03-26"
        if body["method"] == "notifications/initialized":
            assert "id" not in body
            return httpx.Response(202)
        assert body["params"] == {"name": "getCollection", "arguments": {"collectionId": uid, "model": "full"}}
        message = {"id": body["id"], "result": {"structuredContent": {"collection": {
            "info": {"name": "Orders", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
            "item": [{"event": [{"script": "SECRET_FIXTURE"}], "name": "Read", "request": {
                "method": "GET", "url": {"raw": "https://example.test/orders?key=SECRET_FIXTURE", "query": [{"key": "key", "value": "SECRET_FIXTURE"}]},
                "header": [{"key": "Authorization", "value": "SECRET_FIXTURE"}],
                "body": {"raw": "SECRET_FIXTURE"},
            }}],
        }}}}
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text=f"data: {json.dumps(message)}\n\n")

    with httpx.Client(transport=httpx.MockTransport(upstream)) as client:
        mcp = AutomationMCP(client, "https://mcp.postman.com/minimal", "fixture-key")
        mcp.initialize()
        collection = mcp.get_postman_collection(uid)
        mcp.close()
    assert methods == ["initialize", "notifications/initialized", "tools/call"]
    assert "SECRET_FIXTURE" not in json.dumps(collection)
    assert collection["item"][0]["request"]["url"] == {"raw": "/orders", "query": [{"key": "key"}]}
