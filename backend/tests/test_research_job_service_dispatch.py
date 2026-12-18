from datetime import datetime
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
import pytest

from app.services import research_job_service


@pytest.mark.parametrize(
    ("dispatch_error", "expected_outcome", "expected_attempt", "expected_job"),
    [
        (
            httpx.ReadTimeout("response timeout"),
            "unknown",
            "outcome_unknown",
            "reconciliation_required",
        ),
        (
            httpx.HTTPStatusError(
                "invalid request",
                request=httpx.Request("POST", "http://agent/v1/research-executions"),
                response=httpx.Response(400),
            ),
            "rejected",
            "failed",
            "failed",
        ),
    ],
)
def test_dispatch_errors_persist_truthful_attempt_and_job_state(
    monkeypatch, dispatch_error, expected_outcome, expected_attempt, expected_job
):
    job_id = uuid4()
    created_attempt = {}
    pool = object()
    data_agent_client = MagicMock()
    data_agent_client.submit_research_execution.side_effect = dispatch_error
    recorded = {}

    monkeypatch.setattr(research_job_service, "get_conversation", lambda **kwargs: {"id": kwargs["conversation_id"]})
    monkeypatch.setattr(
        research_job_service,
        "create_research_job",
        lambda **kwargs: {
            "id": job_id,
            "conversation_id": kwargs["conversation_id"],
            "request_json": kwargs["request_json"],
            "status": "submitted",
            "current_version": None,
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
        },
    )
    def create_attempt(**kwargs):
        created_attempt.update(kwargs)
        return {"id": kwargs["attempt_id"], "status": "prepared"}

    monkeypatch.setattr(research_job_service, "create_research_job_attempt", create_attempt)

    def record_dispatch(**kwargs):
        recorded.update(kwargs)
        return {"attempt_status": expected_attempt, "job_status": expected_job}

    monkeypatch.setattr(research_job_service, "record_initial_agent_dispatch", record_dispatch)

    job = research_job_service.create_research_job_from_initial_request(
        db_pool=pool,
        data_agent_client=data_agent_client,
        conversation_id=uuid4(),
        user_id=uuid4(),
        market="fintech",
        target_segment="urban users",
        objective="Identify adoption barriers",
        geography="Argentina",
        language="es",
        max_results_per_query=5,
    )

    assert job["status"] == expected_job
    assert recorded["outcome"] == expected_outcome
    assert recorded["job_id"] == job_id
    assert recorded["attempt_id"] == created_attempt["attempt_id"]
    assert recorded["error_message"]
    data_agent_client.submit_research_execution.assert_called_once()
