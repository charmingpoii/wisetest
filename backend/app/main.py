import os
from datetime import timedelta
from fastapi import FastAPI, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager

from app.core.config import PRODUCTION_ENVS, settings
from app.core.logging import LOGGER as logger
from app.core.logging import configure_logging
from app.core.time import utc_now
from app.db.base import Base
from app.db.session import engine
from app.api import automation_mcp, model_connections
from app.api import auth, users, roles, documents, document_notes, rag, testcases, dashboard, rule_templates, audit_logs, skills, auto_test, evaluation, feedback, wiki, wiki_notes, ui_test, ui_script


# Configure logging first
configure_logging()

# Ensure directories exist
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
os.makedirs(settings.CHROMA_PERSIST_DIR, exist_ok=True)


def init_db():
    """Create tables and seed initial data."""
    auto_create_db = (
        settings.AUTO_CREATE_DB
        if settings.AUTO_CREATE_DB is not None
        else settings.APP_ENV.lower() not in PRODUCTION_ENVS
    )
    if auto_create_db:
        logger.info("Automatic table creation is enabled")
        Base.metadata.create_all(bind=engine)
    else:
        logger.info("Automatic table creation is disabled; run migrations before startup")

    from app.db.session import SessionLocal
    from app.utils.init_data import seed_data
    from app.services.job_service import reconcile_pending_document_jobs
    db = SessionLocal()
    try:
        seed_data(db)
        queued = reconcile_pending_document_jobs(db)
        if queued:
            logger.info(f"Queued {queued} pending document job(s) during startup reconciliation")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        init_db()
    except Exception:
        logger.exception("Application startup initialization failed")
        raise
    yield
    # Cleanup if needed


app = FastAPI(
    title=settings.APP_NAME,
    description="智能测试平台 - 基于 DeepSeek 大模型",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(auth.router)
app.include_router(model_connections.router)
app.include_router(automation_mcp.router)
app.include_router(users.router)
app.include_router(roles.router)
app.include_router(documents.router)
app.include_router(document_notes.router)
app.include_router(rag.router)
app.include_router(testcases.router)
app.include_router(skills.router)
app.include_router(rule_templates.router)
app.include_router(audit_logs.router)
app.include_router(auto_test.router)
app.include_router(dashboard.router)
app.include_router(evaluation.router)
app.include_router(wiki.router)
app.include_router(wiki_notes.router)
app.include_router(feedback.router)
app.include_router(ui_test.router)
app.include_router(ui_script.router)

@app.get("/")
def root():
    return {"message": f"Welcome to {settings.APP_NAME}", "version": "1.0.0"}


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/ready")
def readiness_check(response: Response):
    from alembic.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from alembic.config import Config

    database_ready = True
    try:
        with engine.connect() as connection:
            current = MigrationContext.configure(connection).get_current_revision()
        config = Config(os.path.join(os.path.dirname(os.path.dirname(__file__)), "alembic.ini"))
        expected = ScriptDirectory.from_config(config).get_current_head()
        migration_ready = bool(current and current == expected)
        from app.db.models import BackgroundJob, WorkerHeartbeat
        from app.db.session import SessionLocal

        cutoff = utc_now() - timedelta(seconds=settings.WORKER_HEARTBEAT_TIMEOUT_SECONDS)
        with SessionLocal() as db:
            worker_online = (
                db.query(WorkerHeartbeat)
                .filter(WorkerHeartbeat.last_seen_at >= cutoff)
                .first()
                is not None
            )
            pending_jobs = db.query(BackgroundJob).filter(BackgroundJob.status == "pending").count()
            running_jobs = db.query(BackgroundJob).filter(BackgroundJob.status == "running").count()
            failed_jobs = db.query(BackgroundJob).filter(BackgroundJob.status == "failed").count()
        ready = migration_ready and worker_online
    except Exception:
        logger.exception("Readiness check failed")
        current = None
        expected = None
        worker_online = False
        pending_jobs = running_jobs = failed_jobs = 0
        ready = False
        database_ready = False
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ready" if ready else "not_ready",
        "database": database_ready,
        "migration": {"current": current, "expected": expected},
        "worker": {"online": worker_online},
        "jobs": {"pending": pending_jobs, "running": running_jobs, "failed": failed_jobs},
    }


@app.exception_handler(Exception)
def global_exception_handler(request, exc):
    logger.opt(exception=exc).error(f"Unhandled request error: {request.method} {request.url.path}")
    return JSONResponse(
        status_code=500,
        content={"code": 500, "message": "Internal server error"}
    )


@app.exception_handler(RequestValidationError)
def request_validation_exception_handler(request, exc: RequestValidationError):
    """Return useful validation locations without echoing request secrets."""
    errors = []
    for error in exc.errors():
        errors.append(
            {
                "loc": list(error.get("loc", ())),
                "type": error.get("type", "value_error"),
                "msg": error.get("msg", "Invalid request"),
            }
        )
    return JSONResponse(
        status_code=422,
        content={"code": 422, "message": "Request validation failed", "detail": errors},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=settings.DEBUG)
