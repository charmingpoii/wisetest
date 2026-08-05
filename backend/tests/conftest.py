import os
import sys
import tempfile
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# -----------------------------------------------------------------------------
# 1. Set test environment variables BEFORE any app module is imported.
# -----------------------------------------------------------------------------
_temp_dir = tempfile.mkdtemp(prefix="smarttest_test_")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("CHROMA_PERSIST_DIR", os.path.join(_temp_dir, "chroma"))
os.environ.setdefault("UPLOAD_DIR", os.path.join(_temp_dir, "uploads"))
os.environ.setdefault("EMBEDDING_BASE_URL", "http://localhost:11434/v1")
os.environ.setdefault("EMBEDDING_MODEL", "bge-m3")
os.environ.setdefault("LLM_BASE_URL", "http://localhost:1234/v1")
os.environ.setdefault("LLM_MODEL", "fake-model")
os.environ.setdefault("LLM_API_KEY", "fake-key")
os.environ.setdefault("LLM_TEMPERATURE", "0.0")
os.environ.setdefault("LLM_GEN_TEMPERATURE", "0.0")
os.environ.setdefault("LLM_TIMEOUT", "1")
os.environ.setdefault("LLM_MAX_RETRIES", "0")
os.environ.setdefault("MAX_UPLOAD_SIZE_MB", "5")
os.environ.setdefault("BACKGROUND_JOBS_INLINE", "true")

# Use a minimal rules file for tests if none is configured.
_project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_default_rules = os.path.join(_project_root, ".ai", "rules", "ai_test_case_rules.md")
if not os.environ.get("TEST_CASE_RULES_PATH"):
    if os.path.exists(_default_rules):
        os.environ["TEST_CASE_RULES_PATH"] = _default_rules
    else:
        _fallback_rules = os.path.join(_temp_dir, "ai_test_case_rules.md")
        with open(_fallback_rules, "w", encoding="utf-8") as f:
            f.write("# Default test case rules for testing\n")
        os.environ["TEST_CASE_RULES_PATH"] = _fallback_rules


# -----------------------------------------------------------------------------
# 2. Stub heavy optional dependencies so tests run without Chroma/LangChain/LLM.
# -----------------------------------------------------------------------------
def _make_fake_message_cls(name: str):
    def _init(self, content: str = "", **kwargs):
        self.content = content
        self.name = name
        for k, v in kwargs.items():
            setattr(self, k, v)

    return type(name, (), {"__init__": _init})


_langchain_mock = MagicMock()
_langchain_mock.schema.HumanMessage = _make_fake_message_cls("HumanMessage")
_langchain_mock.schema.SystemMessage = _make_fake_message_cls("SystemMessage")
_langchain_mock.schema.Document = type(
    "Document",
    (),
    {
        "__init__": lambda self, page_content="", metadata=None: (
            setattr(self, "page_content", page_content),
            setattr(self, "metadata", metadata or {}),
        )
    },
)
_langchain_mock.schema.BaseMessage = _make_fake_message_cls("BaseMessage")

# Expose attributes directly on the schema module as well.
_schema_mock = _langchain_mock.schema
_schema_mock.HumanMessage = _langchain_mock.schema.HumanMessage
_schema_mock.SystemMessage = _langchain_mock.schema.SystemMessage
_schema_mock.Document = _langchain_mock.schema.Document
_schema_mock.BaseMessage = _langchain_mock.schema.BaseMessage

sys.modules["langchain"] = _langchain_mock
sys.modules["langchain.schema"] = _schema_mock
sys.modules["langchain.prompts"] = MagicMock()
sys.modules["langchain.text_splitter"] = MagicMock()

sys.modules["langchain_community"] = MagicMock()
sys.modules["langchain_community.vectorstores"] = MagicMock()
sys.modules["langchain_community.embeddings"] = MagicMock()
sys.modules["langchain_community.document_loaders"] = MagicMock()

sys.modules["langchain_openai"] = MagicMock()

sys.modules["chromadb"] = MagicMock()
sys.modules["openai"] = MagicMock()


# -----------------------------------------------------------------------------
# 3. Mock RAGService singleton so no real Ollama/Chroma/LLM is reached.
# -----------------------------------------------------------------------------
def _build_mock_rag_service():
    """Return a MagicMock that behaves enough like RAGService for tests."""
    mock_instance = MagicMock()

    # llm_gen.invoke(messages) -> message with content="[]"
    mock_llm_gen = MagicMock()
    mock_llm_gen.invoke = MagicMock(return_value=MagicMock(content='[]'))
    mock_instance.llm_gen = mock_llm_gen

    # llm.invoke(messages) -> empty content
    mock_llm = MagicMock()
    mock_llm.invoke = MagicMock(return_value=MagicMock(content=""))
    mock_instance.llm = mock_llm

    mock_instance.search_by_document_ids = MagicMock(return_value=[])
    mock_instance.process_and_index_document = MagicMock(return_value=0)
    mock_instance.load_document = MagicMock(return_value=[])
    mock_instance.search = MagicMock(return_value=[])
    mock_instance.search_with_strategy = MagicMock(return_value=[])
    mock_instance.chat = MagicMock(return_value="")
    mock_instance.vectorstore = MagicMock()
    mock_instance.embeddings = MagicMock()
    mock_instance.strategy = MagicMock()
    mock_instance.strategy.search = MagicMock(return_value=[])
    return mock_instance


_mock_rag = _build_mock_rag_service()

# Inject a fake rag_service module before any production code imports it.
_rag_module_mock = MagicMock()
_rag_module_mock.rag_service = _mock_rag
_rag_module_mock.RAGService = type("RAGService", (), {"__init__": lambda self: None})
_rag_module_mock.load_word_document = MagicMock(return_value=[])
_rag_module_mock.load_markdown_document = MagicMock(return_value=[])
_rag_module_mock.load_excel_document = MagicMock(return_value=[])
_rag_module_mock.load_xmind_document = MagicMock(return_value=[])
sys.modules["app.services.rag_service"] = _rag_module_mock


@pytest.fixture(scope="session")
def mock_rag_service():
    """Expose the mocked RAGService singleton."""
    return _mock_rag


# -----------------------------------------------------------------------------
# 4. Database fixtures
# -----------------------------------------------------------------------------
@pytest.fixture(scope="function")
def db_session():
    """Create a fresh in-memory SQLite DB for each test function."""
    from sqlalchemy.pool import StaticPool
    from app.db.base import Base
    import app.db.models  # noqa: F401 - registers ORM tables on Base.metadata

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def client(db_session):
    """FastAPI TestClient with DB dependency overridden to the test session."""
    from fastapi.testclient import TestClient
    from app.db import session as session_module
    from app.services import wiki_service as wiki_service_module

    # Make background tasks and any direct SessionLocal() usage share the test DB.
    # This must happen BEFORE importing app.main so that modules which capture
    # SessionLocal at import time (e.g. wiki_service) get the test sessionmaker.
    test_session_local = sessionmaker(autocommit=False, autoflush=False, bind=db_session.bind)
    original_db_session_local = session_module.SessionLocal
    original_wiki_session_local = wiki_service_module.SessionLocal
    session_module.SessionLocal = test_session_local
    wiki_service_module.SessionLocal = test_session_local

    from app.main import app
    from app.db.session import get_db
    from app.utils.init_data import seed_data

    seed_data(db_session)

    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    session_module.SessionLocal = original_db_session_local
    wiki_service_module.SessionLocal = original_wiki_session_local


@pytest.fixture(scope="function")
def superadmin_token(client):
    """Login as seeded super admin and return access token."""
    resp = client.post("/auth/login", json={"username": "admin", "password": "admin123"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data.get("code") == 200, data
    return data["data"]["token"]["access_token"]


@pytest.fixture(scope="function")
def authorized_client(client, superadmin_token):
    """TestClient with super admin Authorization header."""
    client.headers.update({"Authorization": f"Bearer {superadmin_token}"})
    return client


# -----------------------------------------------------------------------------
# 5. Utility helpers
# -----------------------------------------------------------------------------
@pytest.fixture(scope="function")
def upload_dir():
    """Return a temporary upload directory for file-based tests."""
    import shutil

    path = tempfile.mkdtemp(prefix="uploads_")
    yield path
    shutil.rmtree(path, ignore_errors=True)
