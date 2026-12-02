from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    secret_key: str
    token_encryption_key: str = ""
    database_url: str
    redis_url: str = "redis://default:7l48GzeeJCTgxZrgan1u8dQNab7jdKVd@redis-11603.c256.us-east-1-2.ec2.cloud.redislabs.com:11603"
    research_inline: bool = False
    cors_origins: str = "http://localhost:3000"
    public_app_url: str = "http://localhost:3000"
    access_token_expire_minutes: int = 1440

    hf_token: str = ""
    hf_provider: str = "hf-inference"
    hf_chat_provider: str = "featherless-ai"
    hf_chat_model: str = "meta-llama/Llama-3.1-8B-Instruct"

    tavily_api_key: str = ""
    brave_search_api_key: str = ""
    youtube_api_key: str = ""

    buffer_client_id: str = ""
    buffer_client_secret: str = ""
    buffer_redirect_uri: str = "http://localhost:8000/api/v1/buffer/oauth/callback"
    buffer_api_url: str = "https://api.buffer.com"
    buffer_auth_url: str = "https://auth.buffer.com/auth"
    buffer_token_url: str = "https://auth.buffer.com/token"

    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
