import requests
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.core.exceptions import ServiceUnavailableError
from app.services import executor_llm_service
from app.services.executor_llm_service import call_executor_model


def _settings(api_key="test-key", temperature=None, seed=None):
    return SimpleNamespace(
        EXECUTOR_LLM_BASE_URL="http://127.0.0.1:8080/v1",
        EXECUTOR_LLM_API_KEY=api_key,
        EXECUTOR_LLM_MODEL="qwen4-35b-a3b-gsq-rco-iq3_xxs",
        EXECUTOR_LLM_TIMEOUT_SECONDS=300,
        EXECUTOR_LLM_MAX_TOKENS=6144,
        EXECUTOR_LLM_TEMPERATURE=temperature,
        EXECUTOR_LLM_SEED=seed,
    )


@patch.object(executor_llm_service, "get_settings", return_value=_settings())
@patch("app.services.executor_llm_service.requests.post")
def test_builds_openai_request_and_returns_content(mock_post, _get_settings):
    mock_post.return_value.json.return_value = {
        "choices": [{"message": {"content": "hola"}}]
    }

    result = call_executor_model([{"role": "user", "content": "ping"}])

    assert result == "hola"
    mock_post.assert_called_once()
    args, kwargs = mock_post.call_args
    assert args[0] == "http://127.0.0.1:8080/v1/chat/completions"
    assert kwargs["headers"]["Authorization"] == "Bearer test-key"
    assert kwargs["json"]["model"] == "qwen4-35b-a3b-gsq-rco-iq3_xxs"
    assert kwargs["json"]["messages"] == [{"role": "user", "content": "ping"}]
    assert kwargs["json"]["stream"] is False


@patch.object(executor_llm_service, "get_settings", return_value=_settings(api_key=None))
def test_missing_api_key_raises_unavailable(_get_settings):
    with pytest.raises(ServiceUnavailableError):
        call_executor_model([{"role": "user", "content": "ping"}])


@patch.object(executor_llm_service, "get_settings", return_value=_settings())
@patch("app.services.executor_llm_service.requests.post")
def test_uses_configured_timeout(mock_post, _get_settings):
    mock_post.return_value.json.return_value = {
        "choices": [{"message": {"content": "hola"}}]
    }

    call_executor_model([{"role": "user", "content": "ping"}])

    _args, kwargs = mock_post.call_args
    assert kwargs["timeout"] == 300


@patch.object(executor_llm_service, "get_settings", return_value=_settings())
@patch("app.services.executor_llm_service.requests.post")
def test_executor_timeout_raises_unavailable(mock_post, _get_settings):
    mock_post.side_effect = requests.exceptions.Timeout

    with pytest.raises(ServiceUnavailableError) as exc_info:
        call_executor_model([{"role": "user", "content": "ping"}])

    assert str(exc_info.value) == (
        "El servicio de IA tardó demasiado en responder."
    )


@patch.object(executor_llm_service, "get_settings", return_value=_settings())
@patch("app.services.executor_llm_service.requests.post")
def test_executor_http_error_raises_unavailable(mock_post, _get_settings):
    mock_response = requests.Response()
    mock_response.status_code = 500
    mock_post.return_value.raise_for_status.side_effect = (
        requests.exceptions.HTTPError(response=mock_response)
    )

    with pytest.raises(ServiceUnavailableError) as exc_info:
        call_executor_model([{"role": "user", "content": "ping"}])

    assert str(exc_info.value) == (
        "El servicio de IA respondió con un error."
    )


@patch.object(executor_llm_service, "get_settings", return_value=_settings())
@patch("app.services.executor_llm_service.requests.post")
def test_response_format_is_forwarded_to_the_request(mock_post, _get_settings):
    """S3 (odd/tasks/executor-quality-wave-3.md): the structured-output plumbing —
    a response_format dict reaches the OpenAI-compatible request payload unchanged
    (the channel product_planner.py already uses for json_object drafts)."""
    mock_post.return_value.json.return_value = {
        "choices": [{"message": {"content": '{"body": "hola"}'}}]
    }

    result = call_executor_model(
        [{"role": "user", "content": "ping"}],
        response_format={"type": "json_object"},
    )

    assert result == '{"body": "hola"}'
    _args, kwargs = mock_post.call_args
    assert kwargs["json"]["response_format"] == {"type": "json_object"}


@patch.object(executor_llm_service, "get_settings", return_value=_settings())
@patch("app.services.executor_llm_service.requests.post")
def test_temperature_and_seed_omitted_from_payload_when_unset(mock_post, _get_settings):
    """S1 (odd/tasks/executor-quality-stabilization.md): with EXECUTOR_LLM_TEMPERATURE
    and EXECUTOR_LLM_SEED unset, both keys are OMITTED from the payload — the server
    defaults apply and the pre-S1 behavior is preserved exactly (runs 15/16 varied
    because sampling fell to server defaults)."""
    mock_post.return_value.json.return_value = {
        "choices": [{"message": {"content": "ok"}}]
    }

    call_executor_model([{"role": "user", "content": "ping"}])

    _args, kwargs = mock_post.call_args
    assert "temperature" not in kwargs["json"]
    assert "seed" not in kwargs["json"]


@patch.object(executor_llm_service, "get_settings",
              return_value=_settings(temperature=0.3, seed=1234))
@patch("app.services.executor_llm_service.requests.post")
def test_temperature_and_seed_forwarded_to_payload_when_set(mock_post, _get_settings):
    """S1 (odd/tasks/executor-quality-stabilization.md): when both envs are set,
    temperature and seed travel in the payload of every executor call so sampling
    stops varying run to run."""
    mock_post.return_value.json.return_value = {
        "choices": [{"message": {"content": "ok"}}]
    }

    call_executor_model([{"role": "user", "content": "ping"}])

    _args, kwargs = mock_post.call_args
    assert kwargs["json"]["temperature"] == 0.3
    assert kwargs["json"]["seed"] == 1234


@patch.object(executor_llm_service, "get_settings", return_value=_settings())
@patch("app.services.executor_llm_service.requests.post")
def test_max_tokens_cap_is_forwarded_to_the_request(mock_post, _get_settings):
    """E2E finding (job 2a9bf7dd): with no completion cap the local model
    rambling up to the server default made one section take ~10 minutes
    (~19k tokens at 32 tok/s). The client must send a configured max_tokens
    cap on every executor call."""
    mock_post.return_value.json.return_value = {
        "choices": [{"message": {"content": "ok"}}]
    }

    call_executor_model([{"role": "user", "content": "ping"}])

    _args, kwargs = mock_post.call_args
    assert kwargs["json"]["max_tokens"] == 6144