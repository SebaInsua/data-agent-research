
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):

    # Ollama corre en la segunda PC (worker remoto); verificar en agent/.env para sobreescribir.
    OLLAMA_URL: str = "http://192.168.0.116:11434/api/chat"
    OLLAMA_MODEL: str = "qwen3.5-9b:32k"

    # Ejecutor: Strata (endpoint OpenAI-compatible). La API key se setea en agent/.env;
    # nunca se commitea. El research sigue usando OLLAMA_*. See odd/tasks/executor-agent.md S5.
    EXECUTOR_LLM_BASE_URL: str = "http://127.0.0.1:8080/v1"
    EXECUTOR_LLM_API_KEY: str | None = None
    EXECUTOR_LLM_MODEL: str = "qwen4-35b-a3b-gsq-rco-iq3_xxs"
    # Timeout (segundos) de cada llamada al modelo del ejecutor. Las secciones lentas de
    # Strata pueden superarlo; es configurable para poder ajustarlo sin tocar codigo.
    EXECUTOR_LLM_TIMEOUT_SECONDS: int = 300
    # Cuantas secciones redacta en paralelo el generador de contenido (Strata paraleliza).
    EXECUTOR_CONTENT_CONCURRENCY: int = 6
    # Maximo de secciones del outline. Cada seccion cuesta ~85s en Strata (hasta ~250s
    # bajo carga); sin tope, un outline de 18-23 secciones no entra en el deadline de 15 min.
    EXECUTOR_MAX_OUTLINE_SECTIONS: int = 10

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
