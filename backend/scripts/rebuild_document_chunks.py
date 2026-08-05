"""Queue idempotent SQL/Chroma chunk rebuilds without clearing old vectors."""
import argparse

from app.db.models import Document
from app.db.session import SessionLocal
from app.services.job_service import enqueue_job


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--document-id", type=int, action="append", dest="document_ids")
    parser.add_argument("--all", action="store_true", help="queue every document")
    args = parser.parse_args()
    if not args.all and not args.document_ids:
        parser.error("use --all or at least one --document-id")

    with SessionLocal() as db:
        query = db.query(Document)
        if not args.all:
            query = query.filter(Document.id.in_(args.document_ids))
        documents = query.order_by(Document.id).all()
        for document in documents:
            document.parse_status = "pending"
            document.index_status = "pending"
            document.parse_error = None
            document.index_error = None
            enqueue_job(
                db,
                "document.index",
                {"document_id": document.id},
                created_by=document.uploaded_by,
                dedupe_key=f"document.index:{document.id}",
                run_inline=False,
            )
        db.commit()
        print(f"queued={len(documents)}")


if __name__ == "__main__":
    main()
