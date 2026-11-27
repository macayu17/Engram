from pathlib import Path

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    database_url: str = "postgresql://engram:engram@localhost:5432/engram"
    database_min_pool_size: int = 2
    database_max_pool_size: int = 10
    database_statement_cache_size: int = 100
    extraction_provider: str = "openai"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com/v1"
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    extraction_model: str = "gpt-4o-mini"
    max_memories_injected: int = 5
    max_memory_tokens: int = Field(default=2048, ge=0, le=32768)
    retrieval_threshold: float = 0.3
    dedup_threshold: float = 0.95
    memory_refinement_threshold: float = 0.8
    retrieval_recency_weight: float = 0.05
    retrieval_recency_half_life_days: float = 30.0
    retrieval_keyword_weight: float = 0.3
    retrieval_relative_cutoff: float = 0.08
    enable_reconciliation: bool = True
    reconcile_threshold: float = 0.6
    log_level: str = "info"
    cors_origins: str = "http://localhost:3001"
    engram_service_key: str = ""
    workspace_member_limit: int = Field(default=5, ge=1)
    workspace_memory_limit: int = Field(default=2_000, ge=1)
    workspace_monthly_retrieval_limit: int = Field(default=10_000, ge=1)
    dashboard_url: str = "http://localhost:3001"
    api_public_url: str = "http://localhost:8000"
    mcp_public_url: str = "http://localhost:3000/mcp"
    oauth_access_token_seconds: int = Field(default=3600, ge=60, le=86400)
    oauth_refresh_token_days: int = Field(default=30, ge=1, le=365)
    extraction_job_poll_seconds: float = Field(default=5, ge=0.1, le=300)
    extraction_job_max_attempts: int = Field(default=3, ge=1, le=10)
    extraction_job_lease_seconds: int = Field(default=600, ge=300, le=3600)
    proxy_auth_cache_ttl_seconds: int = 300
    proxy_auth_cache_max_entries: int = 4096
    engram_test_database_url: str = ""
    engram_test_api_url: str = "http://localhost:8000"
    provider_key_encryption_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "provider_key_encryption_key",
            "ENGRAM_PROVIDER_KEY_ENCRYPTION_KEY",
            "PROVIDER_KEY_ENCRYPTION_KEY",
        ),
    )
    engram_test_provider: str = "openai"
    engram_test_model: str = "gpt-4o-mini"

    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env", extra="ignore")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @model_validator(mode="after")
    def validate_hosted_cors(self) -> "Settings":
        if self.engram_service_key and "*" in self.cors_origin_list:
            raise ValueError("Hosted mode requires explicit CORS origins")
        return self


settings = Settings()
