import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager

from app.core.config import settings
from app.core.logging import configure_logging
from app.db.base import Base
from app.db.session import engine
from app.api import auth, users, roles, documents, rag, testcases, dashboard, rule_templates, audit_logs, skills, auto_test, evaluation, wiki


# Configure logging first
configure_logging()

# Ensure directories exist
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
os.makedirs(settings.CHROMA_PERSIST_DIR, exist_ok=True)


def init_db():
    """Create tables and seed initial data."""
    Base.metadata.create_all(bind=engine)
    from app.db.session import SessionLocal
    from app.utils.init_data import seed_data
    db = SessionLocal()
    try:
        seed_data(db)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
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
app.include_router(users.router)
app.include_router(roles.router)
app.include_router(documents.router)
app.include_router(rag.router)
app.include_router(testcases.router)
app.include_router(skills.router)
app.include_router(rule_templates.router)
app.include_router(audit_logs.router)
app.include_router(auto_test.router)
app.include_router(dashboard.router)
app.include_router(evaluation.router)
app.include_router(wiki.router)

# Static files for uploads
if os.path.exists(settings.UPLOAD_DIR):
    app.mount("/uploads", StaticFiles(directory=settings.UPLOAD_DIR), name="uploads")


@app.get("/")
def root():
    return {"message": f"Welcome to {settings.APP_NAME}", "version": "1.0.0"}


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.exception_handler(Exception)
def global_exception_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={"code": 500, "message": f"服务器内部错误: {str(exc)}"}
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=settings.DEBUG)
