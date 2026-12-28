from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "RK-COGNITIVE-GRID"
    app_version: str = "0.1.0"
    app_env: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # Server
    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"

    # CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # PostgreSQL
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str = "rk_cognitive_grid"
    postgres_test_db: str = "rk_cognitive_grid_test"
    postgres_user: str = ""
    postgres_password: str = ""
    database_url: str = ""
    test_database_url: str = ""

    # Neo4j
    neo4j_uri: str = "bolt://127.0.0.1:7687"
    neo4j_user: str = ""
    neo4j_password: str = ""

    # Redis
    redis_url: str = "redis://127.0.0.1:6379/0"

    # Qdrant
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: str = ""
    qdrant_default_collection: str = "rk_grid_documents"

    # Local D: drive storage for uploaded source files
    local_storage_path: str = r"D:\new-project\RK-COGNITIVE-GRID\storage\uploads"

    # Phase 4 Data Ingestion settings
    max_upload_size_bytes: int = 25 * 1024 * 1024  # 25 MB default
    max_batch_upload_files: int = 10
    max_ingestion_retry_attempts: int = 3
    default_workspace_id: str = "default"
    default_owner_id: str = "default"

    # Phase 5 Document Intelligence & Processing settings
    processed_storage_path: str = r"D:\new-project\RK-COGNITIVE-GRID\storage\processed"
    default_chunk_size_chars: int = 1000
    default_chunk_overlap_chars: int = 150
    min_chunk_size_chars: int = 120
    max_processing_timeout_seconds: int = 30
    max_extracted_rows_per_sheet: int = 2000

    # Phase 6 Distributed Data Processing (Celery + Redis)
    celery_broker_url: str = ""
    celery_result_backend: str = ""
    celery_worker_concurrency: int = 2
    celery_task_soft_time_limit_seconds: int = 60
    celery_task_hard_time_limit_seconds: int = 90
    celery_max_retry_attempts: int = 3
    celery_retry_backoff_base_seconds: int = 5
    celery_retry_backoff_max_seconds: int = 120
    celery_stale_job_timeout_seconds: int = 300
    celery_always_eager: bool = False

    # Phase 8 Semantic & Hybrid Search Engine settings
    embedding_provider: str = "local_hash"  # local_hash | sentence_transformers | openai | none
    embedding_model_name: str = "rk-local-hash-v1"
    embedding_dimensions: int = 384
    embedding_version: str = "1.0.0"
    embedding_batch_size: int = 32
    embedding_timeout_seconds: int = 15
    openai_api_key: str = ""
    search_default_top_k: int = 10
    search_max_top_k: int = 100
    search_rrf_k: int = 60
    search_semantic_weight: float = 0.6
    search_keyword_weight: float = 0.4
    search_query_max_chars: int = 1000

    # Phase 9 Advanced RAG & AI Reasoning Engine settings
    llm_provider: str = "none"  # none | openai | ollama
    llm_model_name: str = ""
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1024
    llm_timeout_seconds: int = 30
    llm_max_retries: int = 2
    ollama_base_url: str = "http://127.0.0.1:11434"
    rag_context_token_budget: int = 3000
    rag_max_candidates: int = 20
    rag_max_context_chunks: int = 8
    rag_conversation_history_limit: int = 10
    rag_prompt_version: str = "1.0.0"

    # Phase 10 Multimodal Intelligence settings
    multimodal_storage_path: str = r"D:\new-project\RK-COGNITIVE-GRID\storage\multimodal"
    ai_models_cache_path: str = r"D:\new-project\RK-COGNITIVE-GRID\storage\models"
    ocr_provider: str = "auto"  # auto | tesseract | none
    tesseract_cmd: str = ""
    vision_provider: str = "none"  # none | ollama | openai
    vision_model_name: str = ""
    vision_timeout_seconds: int = 45
    transcription_provider: str = "auto"  # auto | faster_whisper | whisper | none
    transcription_model_name: str = "base"
    transcription_device: str = "cpu"
    transcription_compute_type: str = "int8"
    ffmpeg_cmd: str = ""
    ffprobe_cmd: str = ""
    multimodal_max_image_pixels: int = 40_000_000
    multimodal_max_audio_seconds: int = 3600
    multimodal_max_video_seconds: int = 1800
    multimodal_max_video_frames: int = 30
    multimodal_frame_interval_seconds: int = 5

    # Phase 11 Real-Time Intelligence Pipeline settings
    event_outbox_batch_size: int = 50
    event_max_retry_attempts: int = 3
    event_retry_backoff_base_seconds: int = 5
    event_stale_publish_timeout_seconds: int = 120
    event_ws_max_message_bytes: int = 65536
    event_ws_max_queue_size: int = 100
    event_ws_heartbeat_seconds: int = 30
    event_retention_days: int = 30

    # Phase 12 AI Reliability & Evaluation Framework settings
    eval_max_dataset_records: int = 500
    eval_regression_warn_threshold: float = 0.05
    eval_regression_fail_threshold: float = 0.15
    eval_judge_provider: str = "none"  # none | openai | ollama
    eval_judge_model_name: str = ""

    # Phase 14 Security & Production settings
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "rk-cognitive-grid"
    jwt_audience: str = "rk-cognitive-grid-api"
    jwt_access_token_expire_minutes: int = 30
    jwt_refresh_token_expire_days: int = 7
    rate_limit_requests_per_minute: int = 120
    auth_rate_limit_requests_per_minute: int = 20
    security_enforce_https_headers: bool = True

    # AI provider settings (legacy flag kept for backwards compatibility)
    ai_provider: str = "none"

    @field_validator("api_v1_prefix")
    @classmethod
    def ensure_leading_slash(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        return cleaned if cleaned.startswith("/") else f"/{cleaned}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def resolved_database_url(self) -> str:
        if self.postgres_host and self.postgres_db and self.postgres_user and self.postgres_password:
            user = quote_plus(self.postgres_user)
            password = quote_plus(self.postgres_password)
            return f"postgresql+asyncpg://{user}:{password}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        if self.database_url.strip():
            return self.database_url.strip()
        user = quote_plus(self.postgres_user)
        auth = f"{user}@" if user else ""
        return f"postgresql+asyncpg://{auth}{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"

    @property
    def resolved_test_database_url(self) -> str:
        if self.postgres_host and self.postgres_test_db and self.postgres_user and self.postgres_password:
            user = quote_plus(self.postgres_user)
            password = quote_plus(self.postgres_password)
            return f"postgresql+asyncpg://{user}:{password}@{self.postgres_host}:{self.postgres_port}/{self.postgres_test_db}"
        if self.test_database_url.strip():
            return self.test_database_url.strip()
        user = quote_plus(self.postgres_user)
        auth = f"{user}@" if user else ""
        return f"postgresql+asyncpg://{auth}{self.postgres_host}:{self.postgres_port}/{self.postgres_test_db}"

    @property
    def postgres_configured(self) -> bool:
        return bool(self.database_url.strip() or (self.postgres_host and self.postgres_db and self.postgres_user))

    @property
    def neo4j_configured(self) -> bool:
        return bool(self.neo4j_uri and self.neo4j_user and self.neo4j_password)

    @property
    def redis_configured(self) -> bool:
        return bool(self.redis_url.strip())

    @property
    def resolved_celery_broker_url(self) -> str:
        return (self.celery_broker_url or self.redis_url).strip()

    @property
    def resolved_celery_result_backend(self) -> str:
        return (self.celery_result_backend or self.redis_url).strip()

    @property
    def qdrant_configured(self) -> bool:
        return bool(self.qdrant_url.strip())

    @property
    def local_storage_dir(self) -> Path:
        return Path(self.local_storage_path)

    @property
    def processed_storage_dir(self) -> Path:
        return Path(self.processed_storage_path)


def assert_safe_test_database_url(dev_url: str, test_url: str) -> None:
    """Prevent destructive test cleanup from ever targeting the development database."""
    dev_db = urlparse(dev_url).path.lstrip("/")
    test_db = urlparse(test_url).path.lstrip("/")
    if not test_db or dev_db == test_db or "test" not in test_db.lower():
        raise RuntimeError(
            f"Unsafe test database target '{test_db}'. "
            "Test database must be separate from development database and contain 'test'."
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
