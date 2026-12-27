from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    OLLAMA_URL: str = "http://localhost:11434/api/chat"
    OLLAMA_MODEL: str = "qwen3.5:9b"
    DATABASE_URL: str | None = None
    DATA_AGENT_URL: str = "http://localhost:8001"
    DATA_AGENT_SERVICE_BEARER_TOKEN: SecretStr | None = None
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    # 30 days for a single-user local app; avoids mid-session logouts (was 60 minutes).
    # Note: if .env defines ACCESS_TOKEN_EXPIRE_MINUTES it overrides this default.
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 43200
    # Stock image API keys for the product media feature (product-visual-media).
    # Resolved process-env first, .env via this model as fallback; never committed.
    PEXELS_API_KEY: str | None = None
    PIXABAY_API_KEY: str | None = None

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
