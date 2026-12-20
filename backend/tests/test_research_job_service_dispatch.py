from datetime import datetime
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
import pytest
from uuid import UUID
from app.services import research_job_service
from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
import json
from uuid import UUID


class TestResearchJobContinuationDispatch:
    """T2 S2: Tests for continuation support (previous_job_id injection into dispatch)."""

    def test_dispatch_without_previous_job_id_no_prior_research(self, monkeypatch):
        """RED: When previous_job_id is absent, no prior_research in envelope.
        
        Verifies backward compatibility - normal flow without continuation works as before.
        """
        job_id = uuid4()
        created_attempt = {}
        pool = object()
        conversation_id = uuid4()
        data_agent_client = MagicMock()
        recorded_payloads = []

        monkeypatch.setattr(
            research_job_service, "get_conversation",
            lambda **kwargs: {"id": kwargs["conversation_id"]}
        )

        def create_research_job(**kwargs):
            return {
                "id": job_id,
                "conversation_id": kwargs["conversation_id"],
                "request_json": kwargs["request_json"],
                "status": "submitted",
                "current_version": None,
                "created_at": datetime.now(),
                "updated_at": datetime.now(),
            }

        monkeypatch.setattr(
            research_job_service, "create_research_job",
            create_research_job
        )

        def create_attempt(**kwargs):
            created_attempt.update(kwargs)
            return {"id": kwargs["attempt_id"], "status": "prepared"}

        monkeypatch.setattr(
            research_job_service, "create_research_job_attempt",
            create_attempt
        )

        def record_dispatch(**kwargs):
            recorded_payloads.append(kwargs)
            return {"attempt_status": "running", "job_status": "researching"}

        monkeypatch.setattr(
            research_job_service, "record_initial_agent_dispatch",
            record_dispatch
        )

        def mock_submit(payload, idempotency_key):
            recorded_payloads.append({"payload": payload})
            return httpx.Response(202, json={
                "contract_version": "1.0",
                "execution_id": payload["execution_id"],
                "job_id": payload["job_id"],
                "attempt_id": payload["attempt_id"],
                "state": "accepted",
            })

        data_agent_client.submit_research_execution = mock_submit

        research_job_service.create_research_job_from_initial_request(
            db_pool=pool,
            data_agent_client=data_agent_client,
            conversation_id=conversation_id,
            user_id=uuid4(),
            market="fintech",
            target_segment="urban users",
            objective="Identify adoption barriers",
            geography="Argentina",
            language="es",
            max_results_per_query=5,
        )

        # Find the payload that was sent to agent (recorded twice: once in record_dispatch, once in submit)
        payloads_with_id = [p for p in recorded_payloads if "payload" in p]
        assert len(payloads_with_id) >= 1, "Expected at least one payload submission"
        
        sent_payload = payloads_with_id[0]["payload"]
        # GREEN: No prior_research field when previous_job_id is not provided
        assert "prior_research" not in sent_payload or sent_payload.get("prior_research") is None

    def _dispatch_with_previous(self, monkeypatch, previous_job, previous_result, conversation_id, previous_job_id):
        """Run the dispatch flow with a previous-job reference; return the submitted payload."""
        job_id = uuid4()
        pool = object()
        data_agent_client = MagicMock()
        recorded_payloads = []

        monkeypatch.setattr(research_job_service, "get_conversation",
            lambda **kwargs: {"id": kwargs["conversation_id"]})
        monkeypatch.setattr(research_job_service, "create_research_job",
            lambda **kwargs: {"id": job_id, "conversation_id": kwargs["conversation_id"],
                "request_json": kwargs["request_json"], "status": "submitted",
                "current_version": None, "created_at": datetime.now(), "updated_at": datetime.now()})
        monkeypatch.setattr(research_job_service, "create_research_job_attempt",
            lambda **kwargs: {"id": kwargs["attempt_id"], "status": "prepared"})
        monkeypatch.setattr(research_job_service, "record_initial_agent_dispatch",
            lambda **kwargs: {"attempt_status": "running", "job_status": "researching"})
        monkeypatch.setattr(research_job_service, "get_research_job_by_id",
            lambda **kwargs: previous_job)
        monkeypatch.setattr(research_job_service, "get_research_job_result",
            lambda pool, job_id: previous_result)

        def mock_submit(payload, idempotency_key):
            recorded_payloads.append(payload)
            return httpx.Response(202, json={"contract_version": "1.0",
                "execution_id": payload["execution_id"], "job_id": payload["job_id"],
                "attempt_id": payload["attempt_id"], "state": "accepted"})
        data_agent_client.submit_research_execution = mock_submit

        research_job_service.create_research_job_from_initial_request(
            db_pool=pool, data_agent_client=data_agent_client,
            conversation_id=conversation_id, user_id=uuid4(),
            market="fintech", target_segment="urban users",
            objective="Identify adoption barriers", geography="Argentina",
            language="es", max_results_per_query=5,
            previous_job_id=previous_job_id,
        )
        return recorded_payloads[0] if recorded_payloads else None

    def test_dispatch_with_previous_job_id_injects_prior_research(self, monkeypatch):
        """prior_research is injected into the envelope with the exact contract keys."""
        conversation_id = uuid4()
        prev_id = uuid4()
        previous_job = {"id": prev_id, "conversation_id": conversation_id}
        report = {
            "executive_summary": "Resumen previo",
            "findings": ["hallazgo 1", "hallazgo 2"],
            "scores": [{"area": "demand", "score": 7}],
            "limitations": ["limitacion 1"],
            "evidence_count": 3,
            "evidence": [1, 2, 3],
        }
        previous_result = {"job": previous_job, "result": {"report_jsonb": report}}

        payload = self._dispatch_with_previous(monkeypatch, previous_job, previous_result, conversation_id, prev_id)

        assert payload is not None
        prior = payload.get("prior_research")
        assert prior is not None
        assert set(prior.keys()) == {
            "previous_job_id", "executive_summary", "findings", "scores", "limitations", "evidence_count",
        }
        assert prior["previous_job_id"] == str(prev_id)
        assert prior["executive_summary"] == "Resumen previo"
        assert prior["findings"] == ["hallazgo 1", "hallazgo 2"]
        assert prior["scores"] == [{"area": "demand", "score": 7}]
        assert prior["limitations"] == ["limitacion 1"]
        assert prior["evidence_count"] == 3

    def test_dispatch_previous_job_not_found_raises_resource_not_found(self, monkeypatch):
        """Unknown previous job raises ResourceNotFoundError (maps to 404)."""
        conversation_id = uuid4()
        with pytest.raises(ResourceNotFoundError):
            self._dispatch_with_previous(monkeypatch, None, None, conversation_id, uuid4())

    def test_dispatch_previous_job_different_conversation_raises_business_rule(self, monkeypatch):
        """Previous job in another conversation raises BusinessRuleError (maps to 409)."""
        conversation_id = uuid4()
        prev_id = uuid4()
        previous_job = {"id": prev_id, "conversation_id": uuid4()}  # different conversation
        previous_result = {"job": previous_job, "result": {"report_jsonb": {"evidence_count": 1}}}
        with pytest.raises(BusinessRuleError):
            self._dispatch_with_previous(monkeypatch, previous_job, previous_result, conversation_id, prev_id)

    def test_dispatch_previous_job_without_result_raises_business_rule(self, monkeypatch):
        """Previous job without a finalized result raises BusinessRuleError (maps to 409)."""
        conversation_id = uuid4()
        prev_id = uuid4()
        previous_job = {"id": prev_id, "conversation_id": conversation_id}
        with pytest.raises(BusinessRuleError):
            self._dispatch_with_previous(monkeypatch, previous_job, None, conversation_id, prev_id)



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


class TestResearchTypeDispatch:
    """S1/S3: research_type passthrough into the agent dispatch payload."""

    def _dispatch(self, monkeypatch, **extra):
        job_id = uuid4()
        pool = object()
        data_agent_client = MagicMock()
        recorded_payloads = []

        monkeypatch.setattr(research_job_service, "get_conversation",
            lambda **kwargs: {"id": kwargs["conversation_id"]})
        monkeypatch.setattr(research_job_service, "create_research_job",
            lambda **kwargs: {"id": job_id, "conversation_id": kwargs["conversation_id"],
                "request_json": kwargs["request_json"], "status": "submitted",
                "current_version": None, "created_at": datetime.now(), "updated_at": datetime.now()})
        monkeypatch.setattr(research_job_service, "create_research_job_attempt",
            lambda **kwargs: {"id": kwargs["attempt_id"], "status": "prepared"})
        monkeypatch.setattr(research_job_service, "record_initial_agent_dispatch",
            lambda **kwargs: {"attempt_status": "running", "job_status": "researching"})

        def mock_submit(payload, idempotency_key):
            recorded_payloads.append(payload)
            return httpx.Response(202, json={"contract_version": "1.0",
                "execution_id": payload["execution_id"], "job_id": payload["job_id"],
                "attempt_id": payload["attempt_id"], "state": "accepted"})
        data_agent_client.submit_research_execution = mock_submit

        research_job_service.create_research_job_from_initial_request(
            db_pool=pool, data_agent_client=data_agent_client,
            conversation_id=uuid4(), user_id=uuid4(),
            market="fintech", target_segment="urban users",
            objective="Identify adoption barriers", geography="Argentina",
            language="es", max_results_per_query=5,
            **extra,
        )
        return recorded_payloads[0]

    def test_dispatch_default_research_type_market_validation(self, monkeypatch):
        """S4: without research_type the dispatch carries market_validation (unchanged behavior)."""
        payload = self._dispatch(monkeypatch)
        assert payload.get("research_type") == "market_validation"

    def test_dispatch_niche_discovery_research_type_passthrough(self, monkeypatch):
        """S1: research_type=niche_discovery reaches the agent payload."""
        payload = self._dispatch(monkeypatch, research_type="niche_discovery")
        assert payload.get("research_type") == "niche_discovery"
