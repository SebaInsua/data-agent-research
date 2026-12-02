import httpx

from app.services.data_agent_client import DataAgentClient


def make_client(handler):
    client = DataAgentClient("http://data-agent", timeout=3)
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
