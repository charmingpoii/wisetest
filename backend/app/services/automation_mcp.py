"""Streamable HTTP calls for the two deployment-managed automation servers."""

import json
import re

import httpx


class MCPError(Exception):
    pass


class AutomationMCP:
    def __init__(self, client: httpx.Client, url: str, token: str = ""):
        self.client = client
        self.url = url
        self.headers = {"Accept": "application/json, text/event-stream"}
        if token:
            self.headers["Authorization"] = f"Bearer {token}"
        self.request_id = 0

    def _post(self, method: str, params: dict | None = None, *, notification: bool = False):
        self.request_id += 1
        body = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        if not notification:
            body["id"] = self.request_id
        with self.client.stream("POST", self.url, headers=self.headers, json=body) as response:
            response.raise_for_status()
            if notification:
                return None
            if method == "initialize" and (session := response.headers.get("Mcp-Session-Id")):
                self.headers["Mcp-Session-Id"] = session

            # An MCP call can return one JSON response or an SSE stream of events.
            # Close the stream as soon as the response to this request arrives.
            size = 0
            data: list[str] = []
            sse = response.headers.get("Content-Type", "").startswith("text/event-stream")
            for line in response.iter_lines():
                size += len(line.encode("utf-8")) + 1
                if size > 1024 * 1024:
                    raise MCPError("MCP response exceeds the supported size")
                if not sse:
                    data.append(line)
                elif line.startswith("data:"):
                    data.append(line[5:].lstrip(" "))
                elif not line and data:
                    message = json.loads("\n".join(data))
                    if isinstance(message, dict) and message.get("id") == self.request_id:
                        return self._result(message)
                    data.clear()
            if data:
                return self._result(json.loads("\n".join(data)))
        raise MCPError("MCP returned no response")

    def _result(self, message: dict) -> dict:
        if not isinstance(message, dict) or message.get("id") != self.request_id:
            raise MCPError("MCP response ID mismatch")
        result = message.get("result")
        if "error" in message or not isinstance(result, dict):
            raise MCPError("MCP request failed")
        return result

    def initialize(self):
        result = self._post("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "cc-test", "version": "1.0"},
        })
        if not isinstance(result.get("protocolVersion"), str):
            raise MCPError("MCP returned no protocol version")
        self.headers["MCP-Protocol-Version"] = result["protocolVersion"]
        self._post("notifications/initialized", notification=True)

    def list_tools(self):
        result = self._post("tools/list")
        if not isinstance(result.get("tools"), list):
            raise MCPError("MCP returned no tools list")
        return result["tools"]

    def _call(self, name: str, arguments: dict):
        result = self._post("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise MCPError("MCP tool call failed")
        data = result.get("structuredContent")
        if data is None:
            data = next((node.get("text", "") for node in result.get("content", []) if isinstance(node, dict) and node.get("type") == "text"), "")
            data = json.loads(data)
        return data

    def get_postman_collection(self, collection_uid: str):
        data = self._call("getCollection", {"collectionId": collection_uid, "model": "full"})
        if isinstance(data, dict):
            data = data.get("collection", data)
        return postman_contract(data)

    def run_health_smoke(self):
        data = self._call("run_script", {"script": HEALTH_SMOKE})
        if not isinstance(data, dict) or not isinstance(data.get("success"), bool):
            raise MCPError("k6 returned an unexpected result")
        return data

    def close(self):
        if "Mcp-Session-Id" in self.headers:
            try:
                with self.client.stream("DELETE", self.url, headers=self.headers):
                    pass
            except httpx.HTTPError:
                pass


HEALTH_SMOKE = """import http from 'k6/http';
import { check } from 'k6';

export const options = {
  scenarios: { health: { executor: 'shared-iterations', vus: 1, iterations: 3, maxDuration: '8s', gracefulStop: '0s' } },
  maxRedirects: 0,
  thresholds: { checks: ['rate==1'], http_req_duration: ['p(95)<1000'] },
};

export default function () {
  const response = http.get('http://automation-health-target:8000/health', { timeout: '2s' });
  check(response, { 'health returns 200': (res) => res.status === 200 });
}
"""


def postman_contract(collection):
    """Keep the API shape. Credentials, examples and executable events are supplied separately."""
    if not isinstance(collection, dict) or not isinstance(collection.get("info"), dict):
        raise MCPError("Unexpected Postman collection format")
    schema = collection["info"].get("schema", "")
    if not isinstance(schema, str) or "collection/v2.1" not in schema:
        raise MCPError("Expected a Postman Collection 2.1")

    def names(values):
        if not isinstance(values, list):
            return []
        return [{"key": value["key"]} for value in values if isinstance(value, dict)
                and isinstance(value.get("key"), str) and not value.get("disabled")]

    def items(values, depth=0):
        if not isinstance(values, list) or depth > 20:
            raise MCPError("Unexpected Postman collection folder structure")
        output = []
        for value in values:
            if not isinstance(value, dict):
                continue
            name = str(value.get("name") or "")[:255]
            if isinstance(value.get("item"), list):
                output.append({"name": name, "item": items(value["item"], depth + 1)})
                continue
            request = value.get("request")
            if not isinstance(request, dict):
                continue
            url = request.get("url")
            raw = url.get("raw", "") if isinstance(url, dict) else url
            raw = re.split(r"[?#]", str(raw or ""), maxsplit=1)[0]
            raw = re.sub(r"^(?:(?:https?):\/\/[^/]+|\{\{[^{}]+\}\})", "", raw, flags=re.IGNORECASE)
            if raw and (not raw.startswith("/") or raw.startswith("//")):
                raise MCPError("Postman request must contain a relative path after its base URL")
            output.append({"name": name, "request": {
                "method": request.get("method", "GET"),
                "url": {"raw": raw or "/", "query": names(url.get("query")) if isinstance(url, dict) else []},
                "header": names(request.get("header")),
            }})
        return output

    return {
        "info": {"name": str(collection["info"].get("name") or "Postman")[:255], "schema": schema},
        "item": items(collection.get("item")),
    }
