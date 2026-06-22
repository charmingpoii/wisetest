from pydantic_settings import BaseSettings
from typing import List
import os


class Settings(BaseSettings):
    # App
    APP_NAME: str = "SmartTestPlatform"
    DEBUG: bool = False
    SECRET_KEY: str = os.getenv("SECRET_KEY", "your-secret-key-change-in-production")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 1 day

    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql://postgres:postgres@localhost:5432/testknowledge"
    )

    # CORS
    CORS_ORIGINS: List[str] = ["http://localhost:5173", "http://localhost:3000"]

    # DeepSeek / Local LLM (OpenAI-compatible)
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "https://aicode.cscec.com/v1")
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "sk-_tStrdsRz9vO0-Fnqq0eAw")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "deepseek-v4-pro")
    LLM_TEMPERATURE: float = 0.7
    LLM_MAX_TOKENS: int = 8192  # 单个 scene 生成用例可能较长，适当放宽输出 token 上限
    LLM_TIMEOUT: float = 50.0  # 单请求超时（秒），需小于 nginx proxy_read_timeout
    LLM_MAX_RETRIES: int = 2  # LangChain 内部重试次数
    LLM_MAX_HISTORY_TURNS: int = 5  # 多轮对话时携带的历史轮数上限

    # Embedding (Ollama + BAAI/bge-m3)
    EMBEDDING_BASE_URL: str = os.getenv("EMBEDDING_BASE_URL", "http://localhost:11434/v1")
    EMBEDDING_API_KEY: str = os.getenv("EMBEDDING_API_KEY", "ollama")
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "bge-m3")

    # Vector DB (Chroma)
    CHROMA_PERSIST_DIR: str = os.getenv("CHROMA_PERSIST_DIR", "./data/chroma")

    # AI Test Case Rules
    PROJECT_ROOT: str = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    TEST_CASE_RULES_PATH: str = os.getenv(
        "TEST_CASE_RULES_PATH",
        os.path.join(PROJECT_ROOT, ".ai", "rules", "ai_test_case_rules.md")
    )

    # File Upload
    UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", "./uploads")
    # 单位 MB，可通过 .env 的 MAX_UPLOAD_SIZE_MB 调整（需同步 nginx client_max_body_size）
    MAX_UPLOAD_SIZE_MB: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "5"))
    MAX_UPLOAD_SIZE: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "5")) * 1024 * 1024
    ALLOWED_EXTENSIONS: List[str] = [".pdf", ".docx", ".doc", ".txt", ".md", ".markdown", ".xlsx", ".xls", ".xmind"]

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()
