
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
    # Timeout (segundos) de cada llamada al modelo del ejecutor. Strata puede tardar
    # ~250s bajo carga en secciones largas; 600s da margen para que no expire
    # (odd/tasks/executor-quality-hardening.md S1/T1, antes 300s).
    EXECUTOR_LLM_TIMEOUT_SECONDS: int = 600
    EXECUTOR_LLM_MAX_TOKENS: int = 6144
    # S1 (odd/tasks/executor-quality-stabilization.md): temperatura y seed explicitos
    # del ejecutor. Unset -> se OMITEN del payload (default del server, comportamiento
    # historico; las corridas 15/16 variaron por sampling al default). Seteados ->
    # viajan en el payload de cada llamada para estabilizar la calidad.
    EXECUTOR_LLM_TEMPERATURE: float | None = None
    EXECUTOR_LLM_SEED: int | None = None
    # S2, odd/tasks/executor-quality-stabilization.md: gate de completitud de recetas en el assembler
    EXECUTOR_ENFORCE_RECIPE_COUNT: bool = True
    # Cuantas secciones redacta en paralelo el generador de contenido. Paralelismo alto
    # contra una sola instancia Strata causa contencion y timeouts (job 2daa4c6f: 4 de 10
    # secciones fallaron con concurrency 6); se mantiene bajo (antes 6).
    EXECUTOR_CONTENT_CONCURRENCY: int = 2
    # Retry por seccion con backoff exponencial: un timeout transitorio de Strata no debe
    # descartar una seccion del outline (odd/tasks/executor-quality-hardening.md S1/T1).
    EXECUTOR_CONTENT_MAX_ATTEMPTS: int = 3
    # Base del backoff (segundos); el delay del intento n es base * 2**(n-1).
    EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS: float = 2.0
    # S1 (odd/tasks/executor-section-retry.md): segunda pasada para secciones perdidas
    # por errores transitorios del servicio (run 17: 2 secciones perdidas por
    # ServiceUnavailableError). Tras las oleadas, cada job fallido se re-ejecuta UNA
    # vez en orden de outline, tras un cooldown de EXECUTOR_SECTION_RETRY_COOLDOWN_SECONDS
    # (dormido una sola vez); un segundo fallo es final. El stop del lifecycle suprime
    # el reintento (el job conserva su error original). Sin fallos: ruta inerte.
    EXECUTOR_SECTION_RETRY_ENABLED: bool = True
    EXECUTOR_SECTION_RETRY_COOLDOWN_SECONDS: float = 60.0
    # Pasada de proofreading (correccion de erratas) despues de redactar cada seccion.
    # Best-effort: degrada al borrador si el modelo falla o perturba tokens R-NN. Se puede
    # apagar para ahorrar ~la mitad de las llamadas LLM del generador (A/B calidad vs velocidad).
    EXECUTOR_PROOFREAD_ENABLED: bool = True
    # S1 (odd/tasks/executor-quality-wave-2.md): presupuesto de tiempo del proofread. Si el
    # tiempo restante hasta el deadline de la ejecucion (senal deadline_at via config) es
    # menor que este umbral, el generador omite el proofread de las secciones restantes
    # (conserva el borrador) y emite un warning honesto; nunca rompe la corrida.
    EXECUTOR_PROOFREAD_MIN_REMAINING_SECONDS: float = 120.0
    # S1 (odd/tasks/executor-quality-wave-3.md): tier "rico" del presupuesto de proofread
    # (mas presupuesto cuando hay margen). Con tiempo restante >= este umbral, tras el
    # proofread corre UNA pasada extra de pulido de estilo sobre el body (misma proteccion
    # de tokens R-NN, best-effort: una pasada fallida conserva el body anterior + warning).
    # Sin deadline = tier medio (proofread simple, comportamiento ola 2).
    EXECUTOR_PROOFREAD_RICH_MIN_REMAINING_SECONDS: float = 600.0
    # S7 (odd/tasks/executor-quality-stabilization.md): presupuesto de proofread
    # ASIGNADO por seccion (segundos). La decision de tier (skip/basico/rico) sale de
    # esta asignacion, no del reloj al momento de la seccion: asignacion >= umbral rico
    # -> proofread + pulido; entre el umbral basico y el rico -> proofread; por debajo
    # del basico -> skip honesto (conserva el borrador + warning). El remaining real
    # capela la asignacion cuando el deadline es mas corto (el reloj es el piso, la
    # asignacion el techo). Default 240s: cubre una pasada de proofread completa
    # (Strata ~85s por llamada, hasta ~250s bajo carga) con margen, el doble del umbral
    # basico (120s), y 14 secciones x 240s = 3360s entran holgados en el deadline de
    # 90 min (5400s) — la forma del run 16 (10 outline + 4 elementos de formato).
    EXECUTOR_PROOFREAD_BUDGET_PER_SECTION: float = 240.0
    # S3 (odd/tasks/executor-quality-wave-2.md): sanity-check del draft. Un draft vacio o por
    # debajo de este minimo de caracteres no cuenta como exito: se registra como error de
    # seccion con su detalle. Los errores transitorios (ServiceUnavailableError) conservan
    # el backoff existente.
    EXECUTOR_CONTENT_MIN_SECTION_CHARS: int = 200
    # S2 (odd/tasks/executor-quality-wave-3.md): tamano de oleada para el glossary
    # incremental entre secciones. Dentro de una oleada las secciones se redactan en
    # paralelo como siempre; entre oleadas una llamada LLM corta extrae hechos clave
    # (ingredientes con cantidades, nombres propios, promesas estructurales) de las
    # secciones terminadas y se inyectan en el prompt de draft de la oleada siguiente
    # (best-effort: falla o payload unusable -> solo contexto estatico de ola 2 S4).
    EXECUTOR_GLOSSARY_WAVE_SIZE: int = 4
    # S3 (odd/tasks/executor-quality-wave-3.md): salida estructurada real por seccion.
    # El draft pide response_format json_object y el modelo debe devolver {"body": "..."};
    # un payload malformed es transitorio (retry con el backoff existente) y agotado se
    # registra como error de seccion con su detalle. False conserva la ruta de texto
    # plano historica.
    EXECUTOR_SECTION_STRUCTURED_OUTPUT: bool = True
    # Maximo de secciones del outline. Cada seccion cuesta ~85s en Strata (hasta ~250s
    # bajo carga); sin tope, un outline de 18-23 secciones no entra en el deadline de 15 min.
    EXECUTOR_MAX_OUTLINE_SECTIONS: int = 10
    EXECUTOR_MAX_FORMAT_ELEMENTS: int = 4
    # Plan de medios del producto (imagenes stock + bonuses imprimibles) que el planner
    # adjunta al spec: media_plan (necesidad + query por seccion) y bonus_plan (tipos de
    # bonus). Las queries de imagen las emite el LLM del ejecutor por seccion (T10), con
    # fallback determinista si el modelo falla; bonus_plan sigue siendo determinista.
    # El backend trata los campos ausentes como "sin imagenes, sin bonuses"; apagado emite
    # listas vacias (odd/tasks/product-visual-media.md T1/T10).
    EXECUTOR_MEDIA_PLAN_ENABLED: bool = True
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
