from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    secret_key: str
    token_encryption_key: str = ""
    database_url: str
    redis_url: str = "redis://localhost:6379/0"
    research_inline: bool = False
    cors_origins: str = "http://localhost:3000"
    public_app_url: str = "http://localhost:3000"
    public_api_url: str = Field(
        default="http://localhost:8000",
        validation_alias=AliasChoices("PUBLIC_API_URL", "BASE_URL", "MCP_SERVER_URL"),
    )
    mcp_allowed_hosts: str = ""
    mcp_access_token_expire_seconds: int = 3600
    mcp_refresh_token_expire_days: int = 30
    access_token_expire_minutes: int = 1440

    hf_token: str = ""
    groq_api_key: str = ""
    groq_chat_model: str = "openai/gpt-oss-120b"

    tavily_api_key: str = ""
    exa_api_key: str = Field(default="", validation_alias=AliasChoices("EXA_API_KEY", "EXA_SEARCH_API_KEY"))
    google_api_key: str = Field(default="", validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY"))
    google_search_model: str = "gemini-2.5-flash"
    google_cse_api_key: str = ""
    google_cse_id: str = ""
    ddg_search_enabled: bool = True
    firecrawl_api_key: str = ""
    firecrawl_search_enabled: bool = False
    nimble_api_key: str = ""
    openai_api_key: str = ""
    openai_search_model: str = "gpt-4.1-mini"
    youtube_api_key: str = ""

    @field_validator("database_url", mode="before")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        if isinstance(value, str):
            if value.startswith("postgres://"):
                return value.replace("postgres://", "postgresql+psycopg://", 1)
            if value.startswith("postgresql://"):
                return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value

    buffer_client_id: str = ""
    buffer_client_secret: str = ""
    buffer_redirect_uri: str = "http://localhost:8000/api/v1/buffer/oauth/callback"
    buffer_api_url: str = "https://api.buffer.com"
    buffer_mcp_url: str = "https://mcp.buffer.com/mcp"
    buffer_auth_url: str = "https://auth.buffer.com/auth"
    buffer_token_url: str = "https://auth.buffer.com/token"

    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
