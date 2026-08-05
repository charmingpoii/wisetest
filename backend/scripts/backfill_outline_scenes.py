"""Backfill missing test-outline scenes for existing test cases."""

import argparse
import json
import sys
from pathlib import Path

# Support direct execution from the backend directory and container image.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Recover missing outline scenes without changing test-case scene indexes."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write validated recovered scenes. Without this flag the command is dry-run only.",
    )
    parser.add_argument(
        "--outline-id",
        type=int,
        action="append",
        dest="outline_ids",
        help="Limit recovery to one outline ID. May be provided more than once.",
    )
    args = parser.parse_args()

    from app.db.session import SessionLocal
    from app.services.testcase_scene_recovery import recover_missing_outline_scenes

    with SessionLocal() as db:
        results = recover_missing_outline_scenes(
            db,
            apply=args.apply,
            outline_ids=args.outline_ids,
        )

    payload = [
        {
            "outline_id": result.outline_id,
            "title": result.title,
            "status": result.status,
            "source_type": result.source_type,
            "parsed_count": result.parsed_count,
            "max_scene_index": result.max_scene_index,
            "message": result.message,
        }
        for result in results
    ]
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 1 if any(result["status"] == "error" for result in payload) else 0


if __name__ == "__main__":
    raise SystemExit(main())
