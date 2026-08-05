"""Export feedback for offline RAG experiments without changing live ranking."""
import argparse
import json
from pathlib import Path

from app.db.models import ContentEvaluation
from app.db.session import SessionLocal


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--include-snapshots", action="store_true")
    args = parser.parse_args()

    with SessionLocal() as db:
        evaluations = db.query(ContentEvaluation).filter(ContentEvaluation.is_active.is_(True)).all()
        rows = [{
            "evaluation_id": item.id,
            "target_type": item.target_type,
            "target_key": item.target_key,
            "rating": item.rating,
            "vote": item.vote,
            "tags": item.tags or [],
            "comment": item.comment,
            "context_snapshot": item.context_snapshot if args.include_snapshots else None,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        } for item in evaluations]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps({
            "schema_version": 1,
            "online_ranking_applied": False,
            "evaluation_count": len(rows),
            "evaluations": rows,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"exported={len(rows)} output={args.output}")


if __name__ == "__main__":
    main()
