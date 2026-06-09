from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    app_name: str = "SuperBiz AI Platform API"
    app_env: Literal["local", "development", "test", "staging", "production"] = "local"
    debug: bool = True
    api_prefix: str = "/api"

    secret_key: str = Field(default="change-me-in-env", min_length=8)
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    database_url: str = "postgresql+asyncpg://superbiz:superbiz_password@127.0.0.1:5432/superbiz"
    redis_url: str = "redis://127.0.0.1:6379/0"
    default_admin_username: str = "admin"
    default_admin_password: str = "Admin@123456"
    default_admin_display_name: str = "系统管理员"
    default_admin_email: str = "admin@superbiz.local"

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ]

    log_level: str = "INFO"
    storage_dir: str = "storage"
    max_upload_size_mb: int = 10
    allowed_document_extensions: list[str] = ["txt", "md", "markdown", "pdf", "docx", "html", "htm", "csv"]
    chunk_max_size: int = 800
    chunk_overlap: int = 100
    embedding_provider: Literal["local", "dashscope"] = "local"
    embedding_dimension: int = 1024
    embedding_batch_size: int = 16
    dashscope_api_key: str = ""
    dashscope_embedding_model: str = "text-embedding-v4"
    vector_store_provider: Literal["local", "milvus"] = "local"
    milvus_host: str = "127.0.0.1"
    milvus_port: int = 19530
    minio_health_url: str = "http://127.0.0.1:9000/minio/health/live"
    reranker_enabled: bool = True
    reranker_provider: Literal["local", "dashscope"] = "local"
    reranker_candidate_multiplier: int = 4
    reranker_timeout_seconds: int = 30
    dashscope_rerank_model: str = "qwen3-rerank"
    dashscope_rerank_url: str = "https://dashscope.aliyuncs.com/compatible-api/v1/reranks"
    dashscope_rerank_instruct: str = (
        "Given a web search query, retrieve relevant passages that answer the query."
    )
    llm_provider: Literal["openai_compatible"] = "openai_compatible"
    llm_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    llm_api_key: str = ""
    llm_model: str = "qwen-plus"
    llm_temperature: float = 0.3
    llm_max_tokens: int = 4096
    llm_history_limit: int = 6
    llm_timeout_seconds: float = 60.0
    llm_input_price_per_1k_tokens: float = 0.0
    llm_output_price_per_1k_tokens: float = 0.0
    context_engineering_enabled: bool = True
    memory_enabled: bool = True
    memory_top_k: int = 5
    recent_message_limit: int = 6
    session_summary_threshold: int = 12
    context_max_chars: int = 32000
    memory_store_backend: Literal["db"] = "db"
    task_state_backend: Literal["db"] = "db"
    memory_extractor_provider: Literal["rule", "llm"] = "rule"
    memory_auto_save_min_confidence: float = 0.75
    memory_pending_min_confidence: float = 0.45
    memory_dedup_similarity_threshold: float = 0.86
    memory_embedding_enabled: bool = False
    observability_timeout_seconds: float = 30.0
    observability_default_cluster: str = ""
    observability_default_namespace: str = ""
    prometheus_url: str = ""
    prometheus_token: str = ""
    prometheus_headers_json: str = ""
    loki_url: str = ""
    loki_token: str = ""
    loki_headers_json: str = ""
    alertmanager_url: str = ""
    alertmanager_token: str = ""
    alertmanager_headers_json: str = ""
    otel_enabled: bool = False
    otel_service_name: str = "superbiz-ai-platform"
    otel_exporter_otlp_endpoint: str = ""
    otel_sample_ratio: float = 1.0
    backup_dir: str = "backups"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="SUPERBIZ_",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
