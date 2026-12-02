import requests

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.services.message_adapter import to_ollama_messages


def call_model(
    messages: list,
    tools: list,
    response_format: dict | str | None = None
) -> dict:

    settings = get_settings()

    ollama_messages = to_ollama_messages(messages)

    payload = {
        "model": settings.OLLAMA_MODEL,
        "messages": ollama_messages,
        "tools": tools,
        "stream": False
    }

    if response_format is not None:
        payload["format"] = response_format

    try:
        response = requests.post(
            settings.OLLAMA_URL,
            json=payload,
            timeout=120
        )

        response.raise_for_status()

        return response.json()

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