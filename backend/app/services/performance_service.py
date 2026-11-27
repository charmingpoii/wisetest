"""Generate a bounded k6 program from deployment-managed targets."""

import json
import math
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import settings
from app.services.automation_mcp import MCPError


class LoadParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: str = Field(default="platform-health", min_length=1, max_length=64)
    vus: int = Field(default=2, ge=1, le=10, strict=True)
    iterations: int = Field(default=20, ge=1, le=1000, strict=True)
    p95_ms: int = Field(default=1000, ge=1, le=10000, strict=True)
    error_rate_percent: float = Field(default=0, ge=0, le=20, allow_inf_nan=False)

    @model_validator(mode="after")
    def enough_iterations(self):
        if self.iterations < self.vus:
            raise ValueError("请求总数不能少于虚拟用户数")
        return self


def targets():
    values = json.loads(settings.AUTOMATION_K6_TARGETS) if settings.AUTOMATION_K6_TARGETS else [{
        "id": "platform-health", "name": "平台健康接口", "url": "http://automation-health-target:8000/health", "expected_status": 200,
    }]
    if not isinstance(values, list) or not values or len(values) > 20:
        raise ValueError("性能测试目标配置无效")
    seen = set()
    result = []
    for item in values:
        if not isinstance(item, dict):
            raise ValueError("性能测试目标配置无效")
        target_id, name, url = item.get("id"), item.get("name"), item.get("url")
        status = item.get("expected_status", 200)
        if not all(isinstance(value, str) and value.strip() for value in [target_id, name, url]):
            raise ValueError("性能测试目标配置无效")
        parsed = urlsplit(url)
        if (len(target_id) > 64 or len(name) > 100 or len(url) > 2048 or target_id in seen
                or parsed.scheme not in ("https", "http") or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or isinstance(status, bool) or not isinstance(status, int) or not 100 <= status <= 599):
            raise ValueError("性能测试目标配置无效")
        seen.add(target_id)
        result.append({"id": target_id, "name": name, "url": url, "expected_status": status})
    return result


def build_load_script(parameters, target):
    config = json.dumps({**parameters.model_dump(), "url": target["url"], "expected_status": target["expected_status"]}, ensure_ascii=True)
    return """import http from 'k6/http';
import { check } from 'k6';
import { Rate } from 'k6/metrics';
const config = """ + config + """;
const errors = new Rate('cc_test_errors');
export const options = {
  scenarios: { load: { executor: 'shared-iterations', vus: config.vus, iterations: config.iterations, maxDuration: '30s', gracefulStop: '0s' } },
  maxRedirects: 0,
  thresholds: { cc_test_errors: ['rate<=' + config.error_rate_percent / 100], http_req_duration: ['p(95)<=' + config.p95_ms] },
};
export default function () {
  const res = http.get(config.url, { timeout: '2s' });
  const ok = check(res, { 'expected HTTP status': r => r.status === config.expected_status });
  errors.add(!ok);
}
export function handleSummary(data) {
  return { stdout: 'CC_TEST_K6_SUMMARY=' + JSON.stringify({
    requests: data.metrics.http_reqs?.values.count || 0,
    completed_iterations: data.metrics.iterations?.values.count || 0,
    p95_ms: data.metrics.http_req_duration?.values['p(95)'] || 0,
    error_rate: data.metrics.cc_test_errors?.values.rate ?? 1,
  }) + '\\n' };
}
"""


def run_load(mcp, parameters, target):
    result = mcp._call("run_script", {"script": build_load_script(parameters, target)})
    if not isinstance(result, dict) or not isinstance(result.get("success"), bool):
        raise MCPError("k6 返回了无效结果")
    output = str(result.get("stdout") or "")
    summary = next((line.split("CC_TEST_K6_SUMMARY=", 1)[1] for line in output.splitlines() if "CC_TEST_K6_SUMMARY=" in line), None)
    if summary is None:
        raise MCPError("k6 未返回可验证的指标")
    metrics = json.loads(summary)
    for name in ("requests", "completed_iterations", "p95_ms", "error_rate"):
        value = metrics.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise MCPError("k6 返回了无效指标")
    passed = (result["success"] and metrics["completed_iterations"] == parameters.iterations
              and metrics["requests"] == parameters.iterations and metrics["p95_ms"] <= parameters.p95_ms
              and metrics["error_rate"] <= parameters.error_rate_percent / 100)
    return {"passed": bool(passed), "target": {"id": target["id"], "name": target["name"]},
            "parameters": parameters.model_dump(), "metrics": metrics, "output": output[:12000]}
