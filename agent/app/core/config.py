
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):

    # Ollama corre en la segunda PC (worker remoto); verificar en agent/.env para sobreescribir.
    OLLAMA_URL: str = "http://192.168.0.116:11434/api/chat"
    OLLAMA_MODEL: str = "qwen3.5-9b:32k"

    DATABASE_URL: str | None = None
    TAVILY_API_KEY: str | None = None

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
