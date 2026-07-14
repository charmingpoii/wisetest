from pydantic_settings import BaseSettings
from typing import List, Optional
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
    # 单位 MB，可通过 .env 的 MAX_UPLOAD_SIZE_MB 调整（需同步 nginx client_max_body_size）
    MAX_UPLOAD_SIZE_MB: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "5"))
    MAX_UPLOAD_SIZE: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "5")) * 1024 * 1024
    ALLOWED_EXTENSIONS: List[str] = [".pdf", ".docx", ".doc", ".txt", ".md", ".markdown", ".xlsx", ".xls", ".xmind"]

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()
