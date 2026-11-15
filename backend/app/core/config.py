from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.db.url import extract_database_name, normalize_mongodb_uri


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: Literal["development", "staging", "production"] = "development"
    app_name: str = "MCP Nexus API"
    api_v1_prefix: str = "/api/v1"

    mongodb_uri: str = "mongodb://localhost:27017/mcp_nexus"
    mongodb_db_name: str = "mcp_nexus"
    database_url: str = ""
    mongodb_max_pool_size: int = 50
    mongodb_min_pool_size: int = 5
    mongodb_server_selection_timeout_ms: int = 5000

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    credential_encryption_key: str = Field(
        default="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        description="Base64-encoded 32-byte Fernet key. Must be overridden in production.",
    )
    dev_jwt_secret: str = Field(
        default="dev-only-change-before-staging-or-production-32chars",
        description="HS256 secret used only when ENABLE_DEV_AUTH=true in non-production.",
    )
    max_request_body_bytes: int = 1_048_576
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Keycloak OIDC
    keycloak_server_url: str = "http://localhost:8080"
    keycloak_realm: str = "mcp-nexus"
    keycloak_client_id: str = "mcp-nexus-frontend"
    keycloak_audience: str = "mcp-nexus-api"
    keycloak_jwks_cache_ttl_seconds: int = 300

    # Explicit development authentication switch
    enable_dev_auth: bool = False

    # Google OAuth (Per-user developer login & tool credentials)
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = "http://localhost:5173/auth/google/callback"
    google_oauth_keys_file: str = "~/.gmail-mcp/gcp-oauth.keys.json"
    oauth_cache_dir: str = "~/.mcp_nexus/oauth"

    # Atlassian / Jira OAuth (Per-user developer Jira credentials)
    atlassian_oauth_client_id: str = ""
    atlassian_oauth_client_secret: str = ""
    atlassian_oauth_redirect_uri: str = "http://localhost:5173/auth/atlassian/callback"

    default_execution_timeout_ms: int = 30_000
    approval_expiry_minutes: int = 60
    mcp_allow_local_http_upstreams: bool = True
    mcp_allowed_http_hosts: list[str] = ["localhost", "127.0.0.1", "mcp-gateway.internal"]
    mcp_allowed_stdio_commands: list[str] = ["python", "python3", "uv", "uvx", "npx", "node"]
    mcp_max_output_bytes: int = 262_144
    mcp_default_concurrency_limit: int = 8
    mcp_circuit_breaker_threshold: int = 3
    mcp_circuit_breaker_cooldown_seconds: int = 30
    mcp_diagnostic_raw_logging: bool = False

    # Phase 4: Pinecone Vector Store & Embeddings
    pinecone_api_key: str = ""
    pinecone_index_name: str = "mcp-tools-v1"
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"
    pinecone_index_host: str = ""
    pinecone_in_memory: bool = False
    embedding_provider: Literal["sentence_transformers", "local_hash"] = "sentence_transformers"
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimension: int = 384

    # Phase 4: LLM Providers (OpenAI-compatible & Ollama)
    default_llm_provider: Literal["openai_compatible", "ollama", "none"] = "none"
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    openai_default_model: str = "gpt-4o-mini"
    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_default_model: str = "llama3.1:8b"
    llm_request_timeout_seconds: int = 45

    # Phase 4: Multi-Agent & Workflow Guardrails
    agent_max_tool_calls: int = 12
    agent_recursion_limit: int = 25
    agent_max_execution_seconds: int = 120
    agent_max_token_budget: int = 16000
    workflow_max_concurrency: int = 4
    workflow_default_step_timeout_ms: int = 30_000
    workflow_max_step_retries: int = 2

    # Phase 5: Rate Limiting & Telemetry
    rate_limit_requests_per_minute: int = 600
    otel_service_name: str = "mcp-nexus-api"
    otel_exporter_otlp_endpoint: str = ""
    enable_prometheus_metrics: bool = True

    @property
    def keycloak_issuer(self) -> str:
        base = self.keycloak_server_url.rstrip("/")
        return f"{base}/realms/{self.keycloak_realm}"

    @property
    def keycloak_jwks_url(self) -> str:
        return f"{self.keycloak_issuer}/protocol/openid-connect/certs"

    @property
    def keycloak_token_url(self) -> str:
        return f"{self.keycloak_issuer}/protocol/openid-connect/token"

    @property
    def keycloak_auth_url(self) -> str:
        return f"{self.keycloak_issuer}/protocol/openid-connect/auth"

    @property
    def effective_mongodb_uri(self) -> str:
        raw = self.mongodb_uri
        if self.database_url and (
            raw == "mongodb://localhost:27017/mcp_nexus" or raw == ""
        ):
            raw = self.database_url
        return normalize_mongodb_uri(raw)

    @property
    def effective_mongodb_db_name(self) -> str:
        return extract_database_name(self.effective_mongodb_uri, default_db_name=self.mongodb_db_name)

    @model_validator(mode="after")
    def validate_production_safety(self) -> "Settings":
        # Validate URI eagerly so misconfigured schemes fail fast
        _ = self.effective_mongodb_uri
        if self.app_env == "production":
            if self.enable_dev_auth:
                raise ValueError("ENABLE_DEV_AUTH must be False when APP_ENV=production")
            if self.credential_encryption_key == "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=":
                raise ValueError("CREDENTIAL_ENCRYPTION_KEY must be rotated in production")
            if "dev-only" in self.dev_jwt_secret or "REPLACE_WITH_" in self.dev_jwt_secret:
                raise ValueError("DEV_JWT_SECRET default must not be used in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
