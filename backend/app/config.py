"""
config.py — Centralised settings loaded from environment variables.
All secrets stay out of source code; use .env locally or inject via Docker/K8s.
"""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # ── App ──────────────────────────────────────────────────────────────────
    APP_NAME: str = "Smart AI Chatbot"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    ALLOWED_ORIGINS: list[str] = ["http://localhost:3000"]

    # ── Database (PostgreSQL) ─────────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/smart_chatbot"

    # ── Qdrant ───────────────────────────────────────────────────────────────
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_API_KEY: str | None = None            # set for Qdrant Cloud
    QDRANT_HTTPS: bool = False                    # True for Qdrant Cloud

    # ── OpenAI / OpenAI-compatible API (e.g. Groq) ────────────────────────────
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"  # override for Groq etc.
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-large"
    OPENAI_EMBEDDING_DIM: int = 3072              # text-embedding-3-large
    OPENAI_CHAT_MODEL: str = "gpt-4o"
    OPENAI_MAX_TOKENS: int = 1024
    OPENAI_TEMPERATURE: float = 0.0               # deterministic answers

    # ── Embeddings ────────────────────────────────────────────────────────────
    # EMBEDDING_PROVIDER options:
    #   "hf"     → HuggingFace Inference API (FREE, fast, needs HF_API_TOKEN)
    #   "bge"    → local BAAI/bge-small-en-v1.5 on CPU (free, slower)
    #   "openai" → OpenAI text-embedding-3-large (paid, fastest)
    EMBEDDING_PROVIDER: str = "openai"            # "openai" | "hf" | "bge"
    BGE_MODEL_NAME: str = "BAAI/bge-small-en-v1.5"
    BGE_EMBEDDING_DIM: int = 384
    HF_API_TOKEN: str = ""                        # https://huggingface.co/settings/tokens
    HF_EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"  # 384 dims, free tier

    # ── Redis ────────────────────────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"
    CACHE_TTL_SECONDS: int = 3600

    # ── Telegram Bot ─────────────────────────────────────────────────────────
    # Each chat stores its own bot token — only a base URL is needed server-side
    # so Telegram can reach your backend with webhooks.
    # Set this to the public HTTPS URL of your backend (e.g. via ngrok locally).
    TELEGRAM_WEBHOOK_BASE_URL: str = ""    # e.g. https://abc123.ngrok.io

    # ── Chunking ──────────────────────────────────────────────────────────────
    CHUNK_SIZE_TOKENS: int = 600
    CHUNK_OVERLAP_TOKENS: int = 75

    # ── Retrieval ────────────────────────────────────────────────────────────
    RETRIEVER_TOP_K: int = 6
    RETRIEVER_SCORE_THRESHOLD: float = 0.30       # discard low-relevance chunks

    # ── File upload ──────────────────────────────────────────────────────────
    MAX_UPLOAD_SIZE_MB: int = 50
    UPLOAD_DIR: str = "/tmp/uploads"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )

    @property
    def embedding_dim(self) -> int:
        """Return dimension that matches the configured embedding provider."""
        if self.EMBEDDING_PROVIDER in ("bge", "hf"):
            return self.BGE_EMBEDDING_DIM  # both bge-small and all-MiniLM-L6-v2 = 384
        return self.OPENAI_EMBEDDING_DIM


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton — call get_settings() everywhere."""
    return Settings()
