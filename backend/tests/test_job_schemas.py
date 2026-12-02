from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.job import CreateJobRequest, RespondToInterventionRequest


def test_create_job_request_accepts_valid_payload():
    request = CreateJobRequest(
        conversation_id=uuid4(),
        instructions="Limpiar el archivo",
        file_ids=[uuid4()],
    )
    assert request.instructions == "Limpiar el archivo"
    assert len(request.file_ids) == 1


def test_create_job_request_rejects_blank_instructions():
    with pytest.raises(ValidationError):
        CreateJobRequest(
            conversation_id=uuid4(),
            instructions="   ",
            file_ids=[uuid4()],
        )


def test_create_job_request_requires_at_least_one_file():
    with pytest.raises(ValidationError):
        CreateJobRequest(
            conversation_id=uuid4(),
            instructions="Procesar",
            file_ids=[],
        )


def test_intervention_response_rejects_blank_text():
    with pytest.raises(ValidationError):
        RespondToInterventionRequest(response="  ")
