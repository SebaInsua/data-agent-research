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