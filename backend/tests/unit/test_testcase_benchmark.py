import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest


spec = importlib.util.spec_from_file_location('benchmark_runner', Path(__file__).resolve().parents[3] / 'scripts/run_testcase_benchmark.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def test_benchmark_resume_exports_all_pages_without_storing_credentials(tmp_path, monkeypatch):
    suite = tmp_path / 'suite.json'
    suite.write_text(json.dumps([{'sample_id': 'one', 'source': 'A requirement'}]), encoding='utf-8')
    args = SimpleNamespace(suite=suite, output=tmp_path / 'result.json', limit=1, base_url='https://app.test/api', connection_id=1, review_rounds=0, no_planner=False, timeout=1)
    calls = []
    def serve(request):
        calls.append(request)
        assert request.headers['Authorization'] == 'Bearer private-test-token'
        if request.url.path.endswith('create-agentic'):
            data = {'id': 9}
        elif request.url.path.endswith('generate-agentic'):
            data = {'run_id': 10}
        elif 'generation-runs' in request.url.path:
            data = {'status': 'completed'}
        else:
            start = int(request.url.params['skip'])
            data = {'total': 501, 'items': [{'id': i} for i in range(start, min(start + 500, 501))]}
        return httpx.Response(200, json={'data': data})
    client = httpx.Client
    monkeypatch.setenv('BENCHMARK_ACCESS_TOKEN', 'private-test-token')
    monkeypatch.setattr(runner.httpx, 'Client', lambda **kwargs: client(**kwargs, transport=httpx.MockTransport(serve)))
    runner.run(args)
    assert len(json.loads(args.output.read_text())['samples'][0]['cases']['items']) == 501
    assert 'private-test-token' not in args.output.read_text()
    calls.clear()
    runner.run(args)
    assert all(request.method == 'GET' for request in calls)
    suite.write_text(json.dumps([{'sample_id': 'one', 'source': 'Changed requirement'}]))
    with pytest.raises(ValueError, match='different endpoint, suite'):
        runner.run(args)
