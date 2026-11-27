"""Run a bounded, resumable quality benchmark through the real application API.

Set BENCHMARK_ACCESS_TOKEN locally; never write it to the result artifact.
Human review is required for reference_checks and competitors must use the same suite.
"""
import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import httpx


def run(args):
    token = os.environ.get('BENCHMARK_ACCESS_TOKEN')
    if not token:
        raise ValueError('Set BENCHMARK_ACCESS_TOKEN in the local environment')
    suite = json.loads(args.suite.read_text(encoding='utf-8'))
    if args.limit < 1 or args.limit > len(suite):
        raise ValueError('limit must be between one and the suite size')
    identity = {'base_url': args.base_url.rstrip('/'), 'suite_sha256': hashlib.sha256(args.suite.read_bytes()).hexdigest(), 'review_rounds': args.review_rounds, 'enable_planner': not args.no_planner}
    result = json.loads(args.output.read_text(encoding='utf-8')) if args.output.exists() else {**identity, 'samples': []}
    if any(result.get(key) != value for key, value in identity.items()):
        raise ValueError('Output belongs to a different endpoint, suite or review configuration; use another output file')
    def save():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix('.partial.json')
        temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(args.output)
    with httpx.Client(base_url=args.base_url.rstrip('/'), headers={'Authorization': 'Bearer ' + token}, timeout=60) as client:
        def call(method, path, **kwargs):
            response = client.request(method, path, **kwargs)
            response.raise_for_status()
            return response.json()['data']
        for sample in suite[:args.limit]:
            row = next((r for r in result['samples'] if r['sample_id'] == sample['sample_id'] and r['connection_id'] == args.connection_id), None)
            if not row:
                outline = call('POST', '/testcases/outlines/create-agentic', data={'title': 'Benchmark ' + sample['sample_id'], 'supplement': sample['source']})
                config = {'max_review_rounds': str(args.review_rounds), 'enable_planner': str(not args.no_planner).lower()}
                if args.connection_id is not None:
                    config['model_connection_id'] = str(args.connection_id)
                started = call('POST', f"/testcases/outlines/{outline['id']}/generate-agentic", data=config)
                row = {**sample, 'connection_id': args.connection_id, 'outline_id': outline['id'], 'run_id': started['run_id'], 'human_annotations': None}
                result['samples'].append(row)
                save()
            deadline = time.monotonic() + args.timeout
            while time.monotonic() < deadline:
                current = call('GET', f"/testcases/generation-runs/{row['run_id']}")
                row['run'] = current
                save()
                if current['status'] in {'completed', 'partial_failed', 'failed', 'cancelled'}:
                    items, total = [], None
                    while total is None or len(items) < total:
                        page = call('GET', f"/testcases/outlines/{row['outline_id']}/test-cases", params={'limit': 500, 'skip': len(items)})
                        total = page['total']
                        if not page['items']:
                            break
                        items.extend(page['items'])
                    if len(items) != total:
                        raise ValueError('Case export was incomplete; rerun to resume')
                    row['cases'] = {'total': total, 'items': items}
                    save()
                    print(sample['sample_id'], current['status'], 'human_review=pending', flush=True)
                    break
                time.sleep(3)
            else:
                raise TimeoutError(f"Run {row['run_id']} is still active; rerun the same command to resume")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://localhost:8080/api')
    parser.add_argument('--suite', type=Path, default=Path('benchmarks/testcase_quality/suite.json'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--connection-id', type=int)
    parser.add_argument('--limit', type=int, default=1, help='Explicitly opt into larger runs; default one sample')
    parser.add_argument('--review-rounds', type=int, choices=range(5), default=1)
    parser.add_argument('--no-planner', action='store_true', help='Isolate generation/review; record this mode in results')
    parser.add_argument('--timeout', type=int, default=900)
    run(parser.parse_args())
