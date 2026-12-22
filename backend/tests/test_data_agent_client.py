import httpx
import pytest

from app.services.data_agent_client import DataAgentClient, DataAgentConfigurationError


def make_client(handler, service_token=None):
    client = DataAgentClient("http://data-agent", timeout=3, service_token=service_token)
    client.close()
    client._client = httpx.Client(
        base_url="http://data-agent",
        transport=httpx.MockTransport(handler),
    )
    return client


def test_create_plan_posts_payload_and_returns_json():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/tasks/plan"
        assert request.read() == b'{"job_id":"job-1"}'
        return httpx.Response(200, json={"status": "plan_ready"})

    client = make_client(handler)
    assert client.create_plan({"job_id": "job-1"}) == {"status": "plan_ready"}
    client.close()


def test_respond_to_intervention_uses_same_thread_id():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/tasks/interventions/intervention-1/respond"
        assert request.method == "POST"
        assert request.read() == b'{"thread_id":"thread-1","response":"Hoja Enero"}'
        return httpx.Response(200, json={"status": "plan_ready"})

    client = make_client(handler)
    result = client.respond_to_intervention("intervention-1", "thread-1", "Hoja Enero")
    assert result["status"] == "plan_ready"
    client.close()


def test_get_thread_state_uses_thread_id():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/tasks/threads/thread-1/state"
        return httpx.Response(200, json={"thread_id": "thread-1"})

    client = make_client(handler)
    assert client.get_thread_state("thread-1")["thread_id"] == "thread-1"
    client.close()


def test_create_research_execution_uses_contract_auth_and_idempotency_headers():
    payload = {
        "contract_version": "1.0",
        "job_id": "job-id",
        "attempt_id": "attempt-id",
        "execution_id": "execution-id",
        "deadline_at": "2030-01-15T18:30:00Z",
        "market": "fintech",
        "target_segment": "urban users",
        "objective": "Identify adoption barriers",
        "geography": "Argentina",
        "language": "es",
        "max_results_per_query": 5,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/v1/research-executions"
        assert request.headers["authorization"] == "Bearer test-service-token"
        assert request.headers["idempotency-key"] == "execution-id"
        assert request.read() == httpx.Request("POST", "http://data-agent", json=payload).read()
        return httpx.Response(
            202,
            headers={"Location": "/v1/research-executions/execution-id"},
            json={"execution_id": "execution-id", "state": "accepted"},
        )

    client = make_client(handler, service_token="test-service-token")
    response = client.submit_research_execution(payload, idempotency_key="execution-id")
    assert response.status_code == 202
    assert response.headers["Location"].endswith("execution-id")
    client.close()


def test_create_research_execution_fails_closed_without_service_token():
    client = make_client(lambda request: httpx.Response(202), service_token=None)
    with pytest.raises(DataAgentConfigurationError):
        client.submit_research_execution({"execution_id": "execution-id"}, idempotency_key="execution-id")
    client.close()


# ---------------------------------------------------------------------------
# Executor endpoints (F2 T4) - mirror the research contract-v1 pattern
# ---------------------------------------------------------------------------


def test_submit_executor_execution_uses_contract_auth_and_idempotency_headers():
    payload = {
        "contract_version": "1.0",
        "job_id": "job-id",
        "attempt_id": "attempt-id",
        "execution_id": "execution-id",
        "deadline_at": "2030-01-15T18:30:00Z",
        "executor_brief": {
            "concept": {"title_stem": "Recetario food trucks"},
            "mvp_scope": {"format": "pdf", "first_version": "25 recetas"},
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/v1/executor-executions"
        assert request.headers["authorization"] == "Bearer test-service-token"
        assert request.headers["idempotency-key"] == "execution-id"
        assert request.read() == httpx.Request("POST", "http://data-agent", json=payload).read()
        return httpx.Response(
            202,
            headers={"Location": "/v1/executor-executions/execution-id"},
            json={"execution_id": "execution-id", "state": "accepted"},
        )

    client = make_client(handler, service_token="test-service-token")
    response = client.submit_executor_execution(payload, idempotency_key="execution-id")
    assert response.status_code == 202
    assert response.headers["Location"].endswith("execution-id")
    client.close()


def test_submit_executor_execution_fails_closed_without_service_token():
    client = make_client(lambda request: httpx.Response(202), service_token=None)
    with pytest.raises(DataAgentConfigurationError):
        client.submit_executor_execution(
            {"execution_id": "execution-id"}, idempotency_key="execution-id"
        )
    client.close()


def test_get_executor_execution_returns_state_for_polling():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/v1/executor-executions/execution-id"
        assert request.headers["authorization"] == "Bearer test-service-token"
        return httpx.Response(
            200,
            json={"execution_id": "execution-id", "state": "running"},
        )

    client = make_client(handler, service_token="test-service-token")
    response = client.get_executor_execution("execution-id")
    assert response.status_code == 200
    assert response.json()["state"] == "running"
    client.close()


def test_get_executor_execution_does_not_raise_on_error_status():
    # The executor runs ~6-10 min; the poll must tolerate non-200 (caller maps
    # 200/404/410/other to job/attempt transitions), so no raise_for_status.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    client = make_client(handler, service_token="test-service-token")
    response = client.get_executor_execution("execution-id")
    assert response.status_code == 500
    client.close()


# ---------------------------------------------------------------------------
# Research cancellation (F5 T2) - mirrors the get_research_execution pattern
# ---------------------------------------------------------------------------


def test_cancel_research_execution_issues_delete_with_service_auth():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "DELETE"
        assert request.url.path == "/v1/research-executions/execution-id"
        assert request.headers["authorization"] == "Bearer test-service-token"
        return httpx.Response(
            202,
            json={"execution_id": "execution-id", "state": "cancellation_requested"},
        )

    client = make_client(handler, service_token="test-service-token")
    response = client.cancel_research_execution("execution-id")
    assert response.status_code == 202
    assert response.json()["state"] == "cancellation_requested"
    client.close()


def test_cancel_research_execution_does_not_raise_on_error_status():
    # The caller maps 202/200/404/401/503 outcomes to job transitions, so no raise.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    client = make_client(handler, service_token="test-service-token")
    response = client.cancel_research_execution("execution-id")
    assert response.status_code == 404
    client.close()
