from collections import Counter
from hashlib import sha256

from sqlalchemy.orm import Session

from app.db.models import (
    ChatHistory,
    ContentEvaluation,
    Document,
    DocumentChunk,
    WikiPage,
)


class InvalidEvaluationTarget(ValueError):
    pass


def build_target_snapshot(db: Session, target_type: str, target_key: str, user_id: int) -> dict:
    if target_type == "document":
        document = db.query(Document).filter(Document.id == _as_int(target_key)).first()
        if not document:
            raise InvalidEvaluationTarget("Document target does not exist")
        return {
            "document_id": document.id,
            "name": document.original_name,
            "file_type": document.file_type,
        }
    if target_type == "chunk":
        chunk = db.query(DocumentChunk).filter(DocumentChunk.chunk_key == target_key).first()
        if not chunk:
            raise InvalidEvaluationTarget("Chunk target does not exist")
        return {
            "chunk_key": chunk.chunk_key,
            "document_id": chunk.document_id,
            "page_number": chunk.page_number,
            "content": chunk.content,
            "content_hash": chunk.content_hash,
        }
    if target_type == "wiki_page":
        page = db.query(WikiPage).filter(WikiPage.id == _as_int(target_key)).first()
        if not page:
            raise InvalidEvaluationTarget("Wiki page target does not exist")
        content = page.content or ""
        return {
            "page_id": page.id,
            "title": page.title,
            "slug": page.slug,
            "content_hash": sha256(content.encode("utf-8")).hexdigest(),
            "excerpt": content[:4000],
        }
    if target_type == "chat_history":
        history = db.query(ChatHistory).filter(
            ChatHistory.id == _as_int(target_key),
            ChatHistory.user_id == user_id,
        ).first()
        if not history:
            raise InvalidEvaluationTarget("Chat answer target does not exist")
        return {
            "chat_history_id": history.id,
            "question": history.question,
            "answer": history.answer,
            "sources": history.sources or [],
        }
    raise InvalidEvaluationTarget("Unsupported evaluation target")


def create_evaluation(db: Session, user_id: int, data) -> ContentEvaluation:
    snapshot = build_target_snapshot(db, data.target_type, data.target_key, user_id)
    existing = db.query(ContentEvaluation).filter(
        ContentEvaluation.target_type == data.target_type,
        ContentEvaluation.target_key == data.target_key,
        ContentEvaluation.user_id == user_id,
    ).first()
    values = data.model_dump()
    if existing:
        if existing.is_active:
            raise FileExistsError("Evaluation already exists")
        for key in ("rating", "vote", "tags", "comment"):
            setattr(existing, key, values[key])
        existing.context_snapshot = snapshot
        existing.is_active = True
        existing.negative_status = "open"
        evaluation = existing
    else:
        evaluation = ContentEvaluation(
            user_id=user_id,
            context_snapshot=snapshot,
            **values,
        )
        db.add(evaluation)
    db.commit()
    db.refresh(evaluation)
    return evaluation


def evaluation_dict(evaluation: ContentEvaluation, *, include_snapshot: bool = False) -> dict:
    user = evaluation.user
    return {
        "id": evaluation.id,
        "target_type": evaluation.target_type,
        "target_key": evaluation.target_key,
        "user_id": evaluation.user_id,
        "author": {
            "username": user.username if user else None,
            "full_name": user.full_name if user else None,
        },
        "rating": evaluation.rating,
        "vote": evaluation.vote,
        "tags": evaluation.tags or [],
        "comment": evaluation.comment,
        "context_snapshot": evaluation.context_snapshot if include_snapshot else None,
        "is_active": evaluation.is_active,
        "negative_status": evaluation.negative_status,
        "created_at": evaluation.created_at,
        "updated_at": evaluation.updated_at,
    }


def summarize_evaluations(items: list[ContentEvaluation]) -> dict:
    ratings = [item.rating for item in items if item.rating is not None]
    tags = Counter(tag for item in items for tag in (item.tags or []))
    return {
        "total": len(items),
        "rating_count": len(ratings),
        "average_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
        "up_count": sum(item.vote == 1 for item in items),
        "down_count": sum(item.vote == -1 for item in items),
        "tag_counts": dict(tags),
    }


def _as_int(value: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEvaluationTarget("Target key must be an integer") from exc
