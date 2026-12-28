"""LLM client for the executor stage.

The executor uses Strata (an OpenAI-compatible endpoint), NOT the Ollama model
that the research pipeline uses. See odd/tasks/executor-agent.md (S5).
"""

import requests

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError


def call_executor_model(
    messages: list,
    response_format: dict | None = None,
) -> str:
    """Call the executor LLM (Strata, OpenAI-compatible) and return the content.

    Raises ServiceUnavailableError with an honest message when the model is not
    configured or does not respond; never fabricates a response.
    """
    settings = get_settings()

    if not settings.EXECUTOR_LLM_API_KEY:
        raise ServiceUnavailableError(
            "El ejecutor no tiene configurada EXECUTOR_LLM_API_KEY."
        )

    url = settings.EXECUTOR_LLM_BASE_URL.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {settings.EXECUTOR_LLM_API_KEY}"}
    payload = {
        "model": settings.EXECUTOR_LLM_MODEL,
        "messages": messages,
        "stream": False,
        # E2E finding: without a cap the local model rambles to the server
        # default (~19k tokens/section ≈ 10 min at 32 tok/s). A recipe section
        # needs ~2-3k tokens; the cap protects every executor call path.
        "max_tokens": settings.EXECUTOR_LLM_MAX_TOKENS,
    }
    if response_format is not None:
        payload["response_format"] = response_format
    # S1 (odd/tasks/executor-quality-stabilization.md): explicit temperature/seed.
    # Unset -> omitted from the payload (server default, historical behavior
    # preserved exactly); set -> travel in the payload of every executor call so
    # sampling stops varying run to run.
    if settings.EXECUTOR_LLM_TEMPERATURE is not None:
        payload["temperature"] = settings.EXECUTOR_LLM_TEMPERATURE
    if settings.EXECUTOR_LLM_SEED is not None:
        payload["seed"] = settings.EXECUTOR_LLM_SEED

    try:
        response = requests.post(
            url, json=payload, headers=headers, timeout=settings.EXECUTOR_LLM_TIMEOUT_SECONDS
        )
        response.raise_for_status()
        data = response.json()
    except requests.exceptions.Timeout as exc:
        raise ServiceUnavailableError(
            "El servicio de IA tardó demasiado en responder."
        ) from exc
    except requests.exceptions.ConnectionError as exc:
        raise ServiceUnavailableError(
            "El servicio de IA no está disponible."
        ) from exc
    except requests.exceptions.HTTPError as exc:
        raise ServiceUnavailableError(
            "El servicio de IA respondió con un error."
        ) from exc

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ServiceUnavailableError(
            "El servicio de IA devolvió una respuesta vacía."
        ) from exc

    return content