from typing import Any, List, Optional
import json
import os
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_SECRET_KEY = "your-secret-key-change-in-production"
DEFAULT_DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/testknowledge"
DEFAULT_LLM_API_KEY = "local-dev-placeholder-key"
DEFAULT_INITIAL_ADMIN_PASSWORD = "change-this-before-production"
DEFAULT_CORS_ORIGINS = ["http://localhost:5173", "http://localhost:3000"]
PRODUCTION_ENVS = {"production", "prod"}


class Settings(BaseSettings):
    AUTOMATION_POSTMAN_API_KEY: str = ""
    AUTOMATION_POSTMAN_COLLECTION_UIDS: str = ""
    AUTOMATION_K6_ENABLED: bool = False
    AUTOMATION_K6_TARGETS: str = ""
    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
        extra="ignore",
    )

    # App
    APP_ENV: str = "development"
    APP_NAME: str = "SmartTestPlatform"
    DEBUG: bool = False
    SECRET_KEY: str = os.getenv("SECRET_KEY", DEFAULT_SECRET_KEY)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 1 day
    AUTO_CREATE_DB: Optional[bool] = None
    INITIAL_ADMIN_PASSWORD: Optional[str] = None

    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)

    # CORS
    # Keep this source value non-complex so pydantic-settings 2.2.x does not
    # JSON-decode it before the field validator can handle blank values.
    CORS_ORIGINS: Any = DEFAULT_CORS_ORIGINS

    # Generated Python is rendered and statically inspected, never executed by the platform.
    AUTO_TEST_MAX_SPEC_SIZE: int = Field(default=2 * 1024 * 1024, gt=0)
    AUTO_TEST_MAX_OPERATIONS: int = Field(default=100, gt=0)
    AUTO_TEST_AI_BATCH_SIZE: int = Field(default=10, gt=0)
    AUTO_TEST_MAX_VERSIONS: int = Field(default=5, gt=0)
    BACKGROUND_JOBS_INLINE: bool = False
    WORKER_HEARTBEAT_TIMEOUT_SECONDS: int = 30
    FEATURE_PREVIEW_V2: bool = True
    FEATURE_CONTENT_FEEDBACK: bool = True
    FEATURE_WIKI_NOTES: bool = True
    FEEDBACK_RANKING_EXPERIMENT_ENABLED: bool = False
    FEEDBACK_RANKING_WEIGHT: float = 0.0
    PREVIEW_TOKEN_EXPIRE_MINUTES: int = 15
    PREVIEW_CONVERSION_TIMEOUT_SECONDS: int = int(os.getenv("PREVIEW_CONVERSION_TIMEOUT_SECONDS", "180"))

    # UI automation. The Node runner is optional in development; when unset,
    # task execution falls back to a deterministic dry-run with an explicit
    # infrastructure status instead of silently claiming a browser passed.
    UI_TEST_RUNNER_COMMAND: Optional[str] = os.getenv("UI_TEST_RUNNER_COMMAND", "node frontend/ui-runner/run.mjs")
    UI_TEST_RUNNER_WORKDIR: str = os.getenv(
        "UI_TEST_RUNNER_WORKDIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")),
    )
    UI_TEST_RUNNER_TIMEOUT_SECONDS: int = int(os.getenv("UI_TEST_RUNNER_TIMEOUT_SECONDS", "900"))
    UI_TEST_EXPLORER_COMMAND: Optional[str] = os.getenv("UI_TEST_EXPLORER_COMMAND", "node frontend/ui-runner/explore.mjs")
    UI_TEST_DEEPSEEK_EXPLORER_COMMAND: Optional[str] = os.getenv(
        "UI_TEST_DEEPSEEK_EXPLORER_COMMAND",
        "node frontend/ui-runner/deepseek-explore.mjs",
    )
    UI_TEST_EXPLORER_TIMEOUT_SECONDS: int = int(os.getenv("UI_TEST_EXPLORER_TIMEOUT_SECONDS", "600"))
    UI_TEST_AGENT_MAX_TOOL_ROUNDS: int = int(os.getenv("UI_TEST_AGENT_MAX_TOOL_ROUNDS", "30"))
    UI_SCRIPT_MAX_UPLOAD_BYTES: int = Field(default=20 * 1024 * 1024, gt=0)
    UI_SCRIPT_MAX_EXTRACTED_BYTES: int = Field(default=100 * 1024 * 1024, gt=0)
    UI_SCRIPT_MAX_FILES: int = Field(default=2000, gt=0)
    UI_SCRIPT_SANDBOX_ENABLED: bool = False
    # Only the dedicated control-plane worker may call the host Docker API.
    UI_SCRIPT_EXECUTOR_WORKER: bool = False
    UI_SCRIPT_RUNNER_IMAGE: str = "cc-test-script-runner:latest"
    # The runner writes this marker into every result archive. The executor
    # rejects archives without the marker so an old image cannot run silently.
    UI_SCRIPT_RUNNER_CONFIG_VERSION: str = os.getenv(
        "UI_SCRIPT_RUNNER_CONFIG_VERSION",
        "20261019-pre-submit-v1",
    )
    UI_SCRIPT_PROXY_IMAGE: str = "cc-test-script-proxy:latest"
    API_SCRIPT_RUNNER_IMAGE: str = "cc-test-api-script-runner:latest"
    UI_SCRIPT_MAX_FILE_BYTES: int = Field(default=10 * 1024 * 1024, gt=0)
    UI_TEST_CODEX_COMMAND: str = os.getenv("UI_TEST_CODEX_COMMAND", "codex")
    UI_TEST_CODEX_MODEL: str = os.getenv("UI_TEST_CODEX_MODEL", "gpt-5.6-sol")
    UI_TEST_CODEX_BASE_URL: str = os.getenv("UI_TEST_CODEX_BASE_URL", "https://ai.input.im")
    UI_TEST_CODEX_TIMEOUT_SECONDS: int = int(os.getenv("UI_TEST_CODEX_TIMEOUT_SECONDS", "540"))
    UI_TEST_ALLOWED_HOSTS: Any = ["localhost", "127.0.0.1"]
    UI_TEST_ARTIFACT_RETENTION_DAYS: int = int(os.getenv("UI_TEST_ARTIFACT_RETENTION_DAYS", "7"))
    UI_TEST_FAILURE_ARTIFACT_RETENTION_DAYS: int = int(os.getenv("UI_TEST_FAILURE_ARTIFACT_RETENTION_DAYS", "14"))
    UI_TEST_ARTIFACT_CLEANUP_INTERVAL_SECONDS: int = int(os.getenv("UI_TEST_ARTIFACT_CLEANUP_INTERVAL_SECONDS", "86400"))
    UI_TEST_PUBLIC_BASE_URL: str = os.getenv("UI_TEST_PUBLIC_BASE_URL", "http://localhost:8000")
    UI_TEST_SMTP_REQUIRED: bool = os.getenv("UI_TEST_SMTP_REQUIRED", "false").lower() == "true"
    UI_TEST_SMTP_HOST: Optional[str] = os.getenv("UI_TEST_SMTP_HOST")
    UI_TEST_SMTP_PORT: int = int(os.getenv("UI_TEST_SMTP_PORT", "587"))
    UI_TEST_SMTP_USERNAME: Optional[str] = os.getenv("UI_TEST_SMTP_USERNAME")
    UI_TEST_SMTP_PASSWORD: Optional[str] = os.getenv("UI_TEST_SMTP_PASSWORD")
    UI_TEST_SMTP_FROM: Optional[str] = os.getenv("UI_TEST_SMTP_FROM")
    UI_TEST_SMTP_USE_TLS: bool = os.getenv("UI_TEST_SMTP_USE_TLS", "true").lower() == "true"

    # DeepSeek / Local LLM (OpenAI-compatible)
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "https://aicode.cscec.com/v1")
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", DEFAULT_LLM_API_KEY)
    LLM_MODEL: str = os.getenv("LLM_MODEL", "deepseek-v4-pro")
    LLM_TEMPERATURE: float = 0.7
    # 结构化生成（场景抽取、测试用例生成）使用更低温度，减少格式抖动和幻觉
    LLM_GEN_TEMPERATURE: float = 0.2
    LLM_MAX_TOKENS: int = 8192  # 单个 scene 生成用例可能较长，适当放宽输出 token 上限
    LLM_TIMEOUT: float = 50.0  # 单请求超时（秒），需小于 nginx proxy_read_timeout
    LLM_MAX_RETRIES: int = 2  # LangChain 内部重试次数
    LLM_MAX_HISTORY_TURNS: int = 5  # 多轮对话时携带的历史轮数上限

    # LLM 成本与预算控制（单位：USD/1K tokens；预算 0 表示不限制）
    LLM_COST_PER_1K_INPUT_TOKENS: float = float(os.getenv("LLM_COST_PER_1K_INPUT_TOKENS", "0.001"))
    LLM_COST_PER_1K_OUTPUT_TOKENS: float = float(os.getenv("LLM_COST_PER_1K_OUTPUT_TOKENS", "0.002"))
    LLM_MAX_TOKENS_PER_OUTLINE: int = int(os.getenv("LLM_MAX_TOKENS_PER_OUTLINE", "0"))
    LLM_MAX_DAILY_COST_PER_USER_USD: float = float(os.getenv("LLM_MAX_DAILY_COST_PER_USER_USD", "0.0"))
    # 并发控制
    LLM_GENERATION_CONCURRENCY: int = int(os.getenv("LLM_GENERATION_CONCURRENCY", "5"))

    EMBEDDING_BASE_URL: str = os.getenv("EMBEDDING_BASE_URL", "http://localhost:11434/v1")
    EMBEDDING_API_KEY: str = os.getenv("EMBEDDING_API_KEY", "ollama")
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "bge-m3")

    # Vector DB (Chroma)
    CHROMA_PERSIST_DIR: str = os.getenv("CHROMA_PERSIST_DIR", "./data/chroma")

    # Retrieval strategy: dense | dense_rerank | hybrid
    RETRIEVAL_STRATEGY: str = os.getenv("RETRIEVAL_STRATEGY", "dense")
    RETRIEVAL_TOP_K: int = int(os.getenv("RETRIEVAL_TOP_K", "20"))
    RETRIEVAL_DENSE_CANDIDATES: int = int(os.getenv("RETRIEVAL_DENSE_CANDIDATES", "100"))

    # Reranker: none | cross_encoder | llm
    RERANKER_TYPE: str = os.getenv("RERANKER_TYPE", "cross_encoder")
    RERANKER_MODEL: str = os.getenv("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
    RERANKER_TOP_K: int = int(os.getenv("RERANKER_TOP_K", "10"))

    # Hybrid search fusion: rrf | weighted
    HYBRID_FUSION_METHOD: str = os.getenv("HYBRID_FUSION_METHOD", "rrf")
    HYBRID_RRF_K: int = int(os.getenv("HYBRID_RRF_K", "60"))
    HYBRID_DENSE_WEIGHT: float = float(os.getenv("HYBRID_DENSE_WEIGHT", "0.5"))
    HYBRID_BM25_WEIGHT: float = float(os.getenv("HYBRID_BM25_WEIGHT", "0.5"))
    # comma-separated metadata keys that should give a small boost when matched by query tokens
    HYBRID_METADATA_BOOST_FIELDS: List[str] = [
        f.strip() for f in os.getenv("HYBRID_METADATA_BOOST_FIELDS", "").split(",") if f.strip()
    ]

    # LLM reranker fallback model (overrides LLM_MODEL when set)
    LLM_RERANKER_MODEL: Optional[str] = os.getenv("LLM_RERANKER_MODEL", None)

    # BM25 tokenizer: char_bigram | jieba
    BM25_TOKENIZER: str = os.getenv("BM25_TOKENIZER", "char_bigram")

    # RAG evaluation datasets default directory
    EVALUATION_DATASET_DIR: str = os.getenv("EVALUATION_DATASET_DIR", "./data/eval_datasets")

    # AI Test Case Rules
    PROJECT_ROOT: str = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    TEST_CASE_RULES_PATH: str = os.getenv(
        "TEST_CASE_RULES_PATH",
        os.path.join(PROJECT_ROOT, ".ai", "rules", "ai_test_case_rules.md")
    )

    # File Upload
    UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", "./uploads")
    STORAGE_BACKEND: str = os.getenv("STORAGE_BACKEND", "local")
    S3_ENDPOINT_URL: Optional[str] = os.getenv("S3_ENDPOINT_URL")
    S3_ACCESS_KEY: Optional[str] = os.getenv("S3_ACCESS_KEY")
    S3_SECRET_KEY: Optional[str] = os.getenv("S3_SECRET_KEY")
    S3_BUCKET: str = os.getenv("S3_BUCKET", "smarttest-documents")
    S3_REGION: Optional[str] = os.getenv("S3_REGION")
    # 单位 MB，可通过 .env 的 MAX_UPLOAD_SIZE_MB 调整（需同步 nginx client_max_body_size）
    MAX_UPLOAD_SIZE_MB: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "5"))
    MAX_UPLOAD_SIZE: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "5")) * 1024 * 1024
    ALLOWED_EXTENSIONS: List[str] = [".pdf", ".docx", ".doc", ".txt", ".md", ".markdown", ".xlsx", ".xls", ".xmind", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp3", ".wav", ".m4a", ".mp4", ".webm", ".mov"]

    @field_validator("AUTO_CREATE_DB", mode="before")
    @classmethod
    def normalize_auto_create_db(cls, value):
        if value == "":
            return None
        return value

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def normalize_cors_origins(cls, value):
        if isinstance(value, str):
            if not value.strip():
                return DEFAULT_CORS_ORIGINS.copy()
            value = json.loads(value)
        if not isinstance(value, list) or not all(isinstance(origin, str) for origin in value):
            raise ValueError("CORS_ORIGINS must be a JSON array of strings")
        return value

    @field_validator("UI_TEST_ALLOWED_HOSTS", mode="before")
    @classmethod
    def normalize_ui_test_allowed_hosts(cls, value):
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return ["localhost", "127.0.0.1"]
            if stripped.startswith("["):
                value = json.loads(stripped)
            else:
                value = stripped.split(",")
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ValueError("UI_TEST_ALLOWED_HOSTS must be a comma-separated string or JSON array")
        return [item.strip().lower().rstrip(".") for item in value if item.strip()]

    @field_validator("UI_TEST_PUBLIC_BASE_URL")
    @classmethod
    def validate_ui_test_public_base_url(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        parsed = urlparse(normalized)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.query or parsed.fragment:
            raise ValueError("UI_TEST_PUBLIC_BASE_URL must be an absolute http(s) base URL")
        return normalized

    @field_validator("UI_TEST_SMTP_PORT")
    @classmethod
    def validate_ui_test_smtp_port(cls, value: int) -> int:
        if value < 1 or value > 65535:
            raise ValueError("UI_TEST_SMTP_PORT must be between 1 and 65535")
        return value

    @model_validator(mode="after")
    def validate_production_config(self):
        if self.APP_ENV.lower() in PRODUCTION_ENVS:
            missing = []
            if not self.SECRET_KEY or self.SECRET_KEY == DEFAULT_SECRET_KEY:
                missing.append("SECRET_KEY")
            if (
                not self.LLM_API_KEY
                or self.LLM_API_KEY == DEFAULT_LLM_API_KEY
                or self.LLM_API_KEY.startswith("sk-your-")
            ):
                missing.append("LLM_API_KEY")
            if not self.DATABASE_URL or self.DATABASE_URL == DEFAULT_DATABASE_URL:
                missing.append("DATABASE_URL")
            if (
                not self.INITIAL_ADMIN_PASSWORD
                or self.INITIAL_ADMIN_PASSWORD in {"admin123", DEFAULT_INITIAL_ADMIN_PASSWORD}
                or len(self.INITIAL_ADMIN_PASSWORD) < 12
            ):
                missing.append("INITIAL_ADMIN_PASSWORD")
            if self.BACKGROUND_JOBS_INLINE:
                missing.append("BACKGROUND_JOBS_INLINE=false")
            public_host = (urlparse(self.UI_TEST_PUBLIC_BASE_URL).hostname or "").lower().rstrip(".")
            if public_host in {"localhost", "127.0.0.1", "::1"}:
                missing.append("UI_TEST_PUBLIC_BASE_URL must not use localhost in production")
            if self.UI_TEST_SMTP_REQUIRED:
                smtp_fields = {
                    "UI_TEST_SMTP_HOST": self.UI_TEST_SMTP_HOST,
                    "UI_TEST_SMTP_USERNAME": self.UI_TEST_SMTP_USERNAME,
                    "UI_TEST_SMTP_PASSWORD": self.UI_TEST_SMTP_PASSWORD,
                    "UI_TEST_SMTP_FROM": self.UI_TEST_SMTP_FROM,
                }
                missing.extend(name for name, value in smtp_fields.items() if not value)
            if missing:
                raise ValueError(
                    f"Production config requires explicit safe values for: {', '.join(missing)}"
                )
        return self


settings = Settings()
