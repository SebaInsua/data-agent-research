import requests

from app.core.config import get_settings
from app.services.message_adapter import to_ollama_messages
from app.core.exceptions import ServiceUnavailableError


def _normalize(data: dict) -> dict:
    """Normalize OpenAI-compatible responses to the shape nodes.py expects.

    nodes.py reads data["message"], data["prompt_eval_count"] and
    data["eval_count"] (Ollama /api/chat shape). OpenAI-compatible servers
    (e.g. Strata) return choices/usage instead. Ollama responses pass
    through unchanged.
    """
    if "message" in data:
        return data

    choices = data.get("choices") or []
    if not choices:
        return data

    usage = data.get("usage") or {}
    data["message"] = choices[0].get("message") or {}
    data["prompt_eval_count"] = usage.get("prompt_tokens", 0)
    data["eval_count"] = usage.get("completion_tokens", 0)
    return data


def call_model(messages: list, tools: list) -> dict:

    settings = get_settings()

    ollama_messages = to_ollama_messages(messages)

    payload = {
        "model": settings.OLLAMA_MODEL,
        "messages": ollama_messages,
        "tools": tools,
        "stream": False
    }

    try:
        response = requests.post(
            settings.OLLAMA_URL,
            json=payload,
            timeout=120
        )

        response.raise_for_status()
        return _normalize(response.json())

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