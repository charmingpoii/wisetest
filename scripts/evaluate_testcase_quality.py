"""Summarize human-reviewed benchmark labels; does not call an LLM judge.

Usage: python scripts/evaluate_testcase_quality.py annotations.json
Each row: sample_id, model, reviewer, requirement_ids, covered_requirement_ids,
case_count, executable_case_count, unsupported_case_count, duplicate_case_count.
Use independent human labels, never generated scene IDs as requirement truth.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path


def evaluate(rows):
    groups = defaultdict(list)
    seen = set()
    for row in rows:
        if not all(row.get(key) for key in ('sample_id', 'model', 'reviewer', 'requirement_ids')):
            raise ValueError('Each sample requires identity, model, reviewer and human requirement IDs')
        key = (row['sample_id'], row['model'])
        if key in seen:
            raise ValueError('Duplicate sample/model label; adjudicate multiple reviewers first')
        seen.add(key)
        required, covered = set(row['requirement_ids']), set(row['covered_requirement_ids'])
        if not covered <= required:
            raise ValueError('Coverage includes unknown requirement IDs')
        count = row['case_count']
        if not isinstance(count, int) or count <= 0:
            raise ValueError('case_count must be positive')
        counts = [row[name] for name in ('executable_case_count', 'unsupported_case_count', 'duplicate_case_count')]
        if any(not isinstance(n, int) or not 0 <= n <= count for n in counts):
            raise ValueError('Case label counts must be between zero and case_count')
        groups[row['model']].append((row['sample_id'], len(required), len(covered), count, *counts))
    return {model: {
        'sample_ids': [r[0] for r in values], 'samples': len(values),
        'requirement_coverage': sum(r[2] for r in values) / sum(r[1] for r in values),
        'executable_case_rate': sum(r[4] for r in values) / sum(r[3] for r in values),
        'unsupported_case_rate': sum(r[5] for r in values) / sum(r[3] for r in values),
        'duplicate_case_rate': sum(r[6] for r in values) / sum(r[3] for r in values),
    } for model, values in groups.items()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('annotations', type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(json.loads(args.annotations.read_text(encoding='utf-8'))), ensure_ascii=False, indent=2))
