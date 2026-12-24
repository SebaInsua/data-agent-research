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


# ==============================================================================
# T1/T2 (research-human-in-the-loop): resource_request mapping + complement
# ==============================================================================


def _sync_job(status="researching", current_version=None):
    job_id = uuid4()
    return {
        "id": job_id,
        "conversation_id": uuid4(),
        "request_json": {"market": "fintech", "target_segment": "urban"},
        "status": status,
        "current_version": current_version,
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
    }


def _sync_attempt(job, status="running"):
    return {
        "id": uuid4(),
        "job_id": job["id"],
        "attempt_no": 1,
        "agent_research_id": str(uuid4()),
        "request_digest": "0" * 64,
        "status": status,
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
        "started_at": datetime.now(),
        "ended_at": None,
        "error_message": None,
    }


def _succeeded_response(execution_id, result):
    return httpx.Response(200, json={
        "contract_version": "1.0",
        "execution_id": str(execution_id),
        "state": "succeeded",
        "created_at": "2026-12-24T00:00:00Z",
        "deadline_at": "2026-12-24T00:15:00Z",
        "result": result,
    })


class TestSyncResourceRequestMapping:
    """T2 (S1): non-empty resource_request maps the job to needs_clarification."""

    def _sync(self, monkeypatch, result, expected_final_status):
        job = _sync_job()
        attempt = _sync_attempt(job)
        client = MagicMock()
        client.get_research_execution.return_value = _succeeded_response(
            attempt["agent_research_id"], result
        )
        settled_job = {**job, "status": expected_final_status, "current_version": 1}

        reads = [job, settled_job]

        def read_job(pool, job_id):
            return reads.pop(0) if reads else settled_job

        monkeypatch.setattr(research_job_service, "get_research_job_by_id", read_job)
        monkeypatch.setattr(
            research_job_service, "get_latest_research_job_attempt",
            lambda pool, job_id: attempt,
        )

        finalize_calls = []

        def fake_finalize(*args, **kwargs):
            finalize_calls.append(kwargs)
            return {"id": uuid4()}

        monkeypatch.setattr(
            research_job_service, "atomic_finalize_attempt_result", fake_finalize
        )

        out = research_job_service.sync_research_job_with_agent(
            db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
        )
        return out, finalize_calls

    def test_non_empty_resource_request_maps_needs_clarification(self, monkeypatch):
        result = {
            "report_status": "insufficient_evidence",
            "resource_request": {
                "items": [{"what": "demanda", "why": "sin evidencias", "suggested_format": "texto"}],
            },
        }
        out, calls = self._sync(monkeypatch, result, "needs_clarification")
        assert len(calls) == 1
        assert calls[0]["final_job_status"] == "needs_clarification"
        assert calls[0]["report_jsonb"] == result
        assert out["status"] == "needs_clarification"

    def test_empty_resource_request_items_stay_review_required(self, monkeypatch):
        result = {"report_status": "completed", "resource_request": {"items": []}}
        out, calls = self._sync(monkeypatch, result, "review_required")
        assert len(calls) == 1
        assert calls[0]["final_job_status"] == "review_required"
        assert out["status"] == "review_required"

    def test_absent_resource_request_stays_review_required(self, monkeypatch):
        """PRESERVE: the normal flow (no resource_request) is unchanged."""
        result = {"report_status": "completed", "summary": "hallazgos"}
        out, calls = self._sync(monkeypatch, result, "review_required")
        assert len(calls) == 1
        assert calls[0]["final_job_status"] == "review_required"
        assert out["status"] == "review_required"

    def test_malformed_resource_request_is_ignored(self, monkeypatch):
        """A non-conforming resource_request shape never diverts the flow."""
        result = {"report_status": "completed", "resource_request": "texto suelto"}
        out, calls = self._sync(monkeypatch, result, "review_required")
        assert len(calls) == 1
        assert calls[0]["final_job_status"] == "review_required"


class TestDispatchComplementResearch:
    """T2 (S1): complement dispatch carries user material as a continuation."""

    MATERIAL = "Notas pegadas por el usuario sobre demanda real del mercado."

    def _setup(self, monkeypatch, job_status="needs_clarification", has_prior=True,
               attempts=None, cas_updated=True, submit_error=None):
        job = _sync_job(status=job_status, current_version=1)
        prior_result = self._prior_result(job) if has_prior else None
        conversation_id = job["conversation_id"]
        attempt1 = _sync_attempt(job, status="succeeded")
        recorded = {"payloads": [], "attempt_kwargs": [], "job_status_calls": [],
                    "polling": [], "created_attempt": None}

        job_reads = {"count": 0}

        def read_job(pool, job_id):
            job_reads["count"] += 1
            # First read inside dispatch sees the live job status; later reads
            # (post-CAS return snapshot) see the advanced researching state.
            return job if job_reads["count"] == 1 else {**job, "status": "researching"}

        monkeypatch.setattr(
            research_job_service, "get_research_job_by_id", read_job,
        )
        monkeypatch.setattr(
            research_job_service, "get_conversation",
            lambda **kwargs: {"id": conversation_id},
        )
        monkeypatch.setattr(
            research_job_service, "get_research_job_result",
            lambda pool, job_id: prior_result,
        )
        monkeypatch.setattr(
            research_job_service, "get_research_job_attempts_for_job",
            lambda pool, job_id: attempts if attempts is not None else [attempt1],
        )

        def create_attempt(**kwargs):
            recorded["created_attempt"] = kwargs
            return {"id": kwargs["attempt_id"], "status": "prepared"}

        def update_job_status(pool, job_id, status, current_status=None):
            recorded["job_status_calls"].append(
                {"status": status, "current_status": current_status}
            )
            return cas_updated

        def update_attempt_status(pool, attempt_id, status, **kwargs):
            recorded["attempt_kwargs"].append({"status": status, **kwargs})
            return True

        monkeypatch.setattr(research_job_service, "create_research_job_attempt", create_attempt)
        monkeypatch.setattr(research_job_service, "update_research_job_status", update_job_status)
        monkeypatch.setattr(research_job_service, "update_research_job_attempt_status", update_attempt_status)
        monkeypatch.setattr(
            research_job_service, "start_research_polling",
            lambda **kwargs: recorded["polling"].append(kwargs),
        )

        def mock_submit(payload, idempotency_key):
            if submit_error is not None:
                raise submit_error
            recorded["payloads"].append(payload)
            return httpx.Response(202, json={
                "contract_version": "1.0",
                "execution_id": payload["execution_id"],
                "job_id": payload["job_id"],
                "attempt_id": payload["attempt_id"],
                "state": "accepted",
            }, headers={"Location": f"/v1/research-executions/{payload['execution_id']}"})

        client = MagicMock()
        client.submit_research_execution = mock_submit
        client.ensure_service_auth_configured = lambda: None
        return job, client, recorded

    @staticmethod
    def _prior_result(job):
        return {
            "job": job,
            "result": {
                "report_jsonb": {
                    "executive_summary": "Resumen previo",
                    "findings": ["hallazgo 1"],
                    "scores": [],
                    "limitations": ["faltan evidencias"],
                    "evidence_count": 2,
                    "evidence": [{"url": "https://example.com/1"}],
                },
            },
        }

    def test_complement_carries_user_material_and_researches(self, monkeypatch):
        job, client, recorded = self._setup(monkeypatch)

        out = research_job_service.dispatch_complement_research(
            db_pool=MagicMock(),
            data_agent_client=client,
            job_id=job["id"],
            user_id=uuid4(),
            material=self.MATERIAL,
            current_status="needs_clarification",
        )

        assert len(recorded["payloads"]) == 1
        payload = recorded["payloads"][0]
        prior = payload["prior_research"]
        assert prior["user_material"] == self.MATERIAL
        assert prior["previous_job_id"] == str(job["id"])
        assert prior["executive_summary"] == "Resumen previo"
        # Continuation model: domain fields of the original request are carried.
        assert payload["market"] == job["request_json"]["market"]
        # New attempt numbered after the existing one.
        assert recorded["created_attempt"]["attempt_no"] == 2
        assert recorded["created_attempt"]["job_id"] == job["id"]
        # CAS transition needs_clarification -> researching happened before dispatch.
        assert {"status": "researching", "current_status": "needs_clarification"} in recorded["job_status_calls"]
        # Attempt settled as running and the poller started for report persistence.
        assert recorded["attempt_kwargs"][0]["status"] == "running"
        assert len(recorded["polling"]) == 1
        assert recorded["polling"][0]["job_id"] == job["id"]
        assert out["status"] == "researching"

    def test_complement_rejects_job_not_needs_clarification(self, monkeypatch):
        job, client, recorded = self._setup(monkeypatch, job_status="review_required")
        with pytest.raises(BusinessRuleError):
            research_job_service.dispatch_complement_research(
                db_pool=MagicMock(), data_agent_client=client,
                job_id=job["id"], user_id=uuid4(),
                material=self.MATERIAL, current_status="review_required",
            )
        assert recorded["payloads"] == []

    def test_complement_requires_finalized_prior_result(self, monkeypatch):
        job, client, recorded = self._setup(monkeypatch, has_prior=False)
        with pytest.raises(BusinessRuleError):
            research_job_service.dispatch_complement_research(
                db_pool=MagicMock(), data_agent_client=client,
                job_id=job["id"], user_id=uuid4(),
                material=self.MATERIAL, current_status="needs_clarification",
            )
        assert recorded["payloads"] == []

    def test_complement_cas_miss_raises_without_dispatch(self, monkeypatch):
        job, client, recorded = self._setup(monkeypatch, cas_updated=False)
        with pytest.raises(BusinessRuleError):
            research_job_service.dispatch_complement_research(
                db_pool=MagicMock(), data_agent_client=client,
                job_id=job["id"], user_id=uuid4(),
                material=self.MATERIAL, current_status="needs_clarification",
            )
        assert recorded["payloads"] == []

    def test_complement_stale_current_status_raises_business_rule(self, monkeypatch):
        job, client, recorded = self._setup(monkeypatch, cas_updated=False)
        with pytest.raises(BusinessRuleError):
            research_job_service.dispatch_complement_research(
                db_pool=MagicMock(), data_agent_client=client,
                job_id=job["id"], user_id=uuid4(),
                material=self.MATERIAL, current_status="review_required",
            )
        assert recorded["payloads"] == []

    def test_complement_dispatch_rejected_marks_attempt_and_job_failed(self, monkeypatch):
        job, client, recorded = self._setup(
            monkeypatch,
            submit_error=httpx.HTTPStatusError(
                "bad request",
                request=httpx.Request("POST", "http://agent/v1/research-executions"),
                response=httpx.Response(400),
            ),
        )
        research_job_service.dispatch_complement_research(
            db_pool=MagicMock(), data_agent_client=client,
            job_id=job["id"], user_id=uuid4(),
            material=self.MATERIAL, current_status="needs_clarification",
        )
        assert recorded["attempt_kwargs"][0]["status"] == "failed"
        job_statuses = [call["status"] for call in recorded["job_status_calls"]]
        assert "failed" in job_statuses
