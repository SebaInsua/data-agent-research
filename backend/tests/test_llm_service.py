import requests
from unittest.mock import patch

import pytest

from app.services.llm_service import call_model
from app.core.exceptions import ServiceUnavailableError


@patch("app.services.llm_service.requests.post")
def test_ollama_timeout(mock_post):

    mock_post.side_effect = requests.exceptions.Timeout

    with pytest.raises(ServiceUnavailableError) as exc_info:
        call_model([], [])

    assert exc_info.value.message == (
        "El servicio de IA tardó demasiado en responder."
    )

@patch("app.services.llm_service.requests.post")
def test_ollama_http_error(mock_post):

    mock_response = requests.Response()
    mock_response.status_code = 500

    mock_post.return_value.raise_for_status.side_effect = (
        requests.exceptions.HTTPError(response=mock_response)
    )

    with pytest.raises(ServiceUnavailableError) as exc_info:
        call_model([], [])

    assert exc_info.value.message == (
        "El servicio de IA respondió con un error."
    )

    assert isinstance(
        exc_info.value.__cause__,
        requests.exceptions.HTTPError
    )

@patch("app.services.llm_service.requests.post")
def test_openai_compatible_response_is_normalized(mock_post):
    """OpenAI-compatible servers (e.g. Strata) return choices/usage;
    nodes.py expects the Ollama shape (message/prompt_eval_count/eval_count)."""

    mock_response = mock_post.return_value
    mock_response.json.return_value = {
        "choices": [{"message": {"role": "assistant", "content": "Four"}}],
        "usage": {"prompt_tokens": 34, "completion_tokens": 29},
    }

    result = call_model([], [])

    assert result["message"] == {"role": "assistant", "content": "Four"}
    assert result["prompt_eval_count"] == 34
    assert result["eval_count"] == 29

@patch("app.services.llm_service.requests.post")
def test_ollama_shape_response_passes_through_unchanged(mock_post):

    mock_response = mock_post.return_value
    mock_response.json.return_value = {
        "message": {"role": "assistant", "content": "Hola"},
        "prompt_eval_count": 10,
        "eval_count": 5,
    }

    result = call_model([], [])

    assert result["message"] == {"role": "assistant", "content": "Hola"}
    assert result["prompt_eval_count"] == 10
    assert result["eval_count"] == 5