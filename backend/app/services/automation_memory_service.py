"""Verified automation experience backed by relational records and vector search."""
import re

from sqlalchemy import or_

from app.core.time import utc_now
from app.db.models import AutomationMemory


SECRET_PATTERN = re.compile(r"(?i)(token|password|secret|api[_-]?key)\s*[:=]\s*[^\s,;]+")


def _redact(value: str, limit: int) -> str:
    return SECRET_PATTERN.sub(r"\1=[REDACTED]", value).strip()[:limit]


def index_memory(db, memory: AutomationMemory) -> None:
    try:
        from langchain.schema import Document
        from app.services.rag_service import rag_service

        document = Document(
            page_content=f"Problem: {memory.problem}\nStrategy: {memory.strategy}",
            metadata={
                "knowledge_kind": "automation_memory",
                "memory_id": memory.id,
                "automation_type": memory.automation_type,
                "resource_type": memory.resource_type,
                "resource_id": memory.resource_id,
            },
        )
        rag_service.vectorstore.add_documents([document], ids=[f"automation-memory-{memory.id}"])
        rag_service.vectorstore.persist()
        memory.vector_status = "indexed"
    except Exception:
        memory.vector_status = "degraded"
    db.commit()


def create_verified_resource_memory(
    db,
    *,
    automation_type: str,
    resource_type: str,
    resource_id: int,
    source_version_id: int,
    execution,
    user,
    problem: str,
    strategy: str,
    static_validation: dict | None = None,
) -> AutomationMemory:
    if execution.status != "passed" or int((execution.aggregate or {}).get("total", 0)) < 1:
        raise ValueError("Only a passed real execution can become long-term memory")
    if static_validation is not None and static_validation.get("status") != "passed":
        raise ValueError("Static validation must pass before experience can be promoted")
    existing = db.query(AutomationMemory).filter_by(resource_type=resource_type, source_execution_id=execution.id).first()
    if existing:
        raise ValueError("This execution has already been saved as experience")
    memory = AutomationMemory(
        automation_type=automation_type,
        scope="project",
        resource_type=resource_type,
        resource_id=resource_id,
        source_version_id=source_version_id,
        source_execution_id=execution.id,
        problem=_redact(problem, 4000),
        strategy=_redact(strategy, 8000),
        verification={
            "static_validation": static_validation or {"status": "passed"},
            "isolated_execution": {"status": execution.status, "aggregate": execution.aggregate or {}, "finished_at": execution.finished_at.isoformat() if execution.finished_at else None},
            "human_evaluation": {"status": "accepted", "evaluated_by": user.id},
        },
        vector_status="pending",
        created_by=user.id,
    )
    db.add(memory)
    db.commit()
    db.refresh(memory)
    index_memory(db, memory)
    db.refresh(memory)
    return memory


def create_verified_memory(db, *, execution, project, user, problem: str, strategy: str) -> AutomationMemory:
    return create_verified_resource_memory(
        db,
        automation_type="api",
        resource_type="auto_test_project",
        resource_id=project.id,
        source_version_id=execution.version_id,
        execution=execution,
        user=user,
        problem=problem,
        strategy=strategy,
        static_validation={"status": "passed"},
    )


def publish_memory(db, memory: AutomationMemory, *, user) -> AutomationMemory:
    memory.scope = "team"
    memory.published_by = user.id
    memory.published_at = utc_now()
    db.commit()
    db.refresh(memory)
    return memory


def search_automation_memories(db, *, automation_type: str, resource_type: str, resource_id: int, query: str, limit: int = 5) -> list[AutomationMemory]:
    allowed = db.query(AutomationMemory).filter(
        AutomationMemory.automation_type == automation_type,
        or_(
            AutomationMemory.scope == "team",
            (AutomationMemory.scope == "project") & (AutomationMemory.resource_type == resource_type) & (AutomationMemory.resource_id == resource_id),
        ),
    )
    by_id = {item.id: item for item in allowed.all()}
    if query.strip() and by_id:
        try:
            from app.services.rag_service import rag_service

            documents = rag_service.vectorstore.similarity_search(query, k=min(20, len(by_id)), filter={"knowledge_kind": "automation_memory"})
            ranked = [by_id.get(int(document.metadata.get("memory_id"))) for document in documents]
            result = [item for item in ranked if item]
            if result:
                return result[:limit]
        except Exception:
            pass
    return allowed.order_by(AutomationMemory.created_at.desc()).limit(limit).all()
