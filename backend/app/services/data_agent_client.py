from typing import Any

import httpx


class DataAgentConfigurationError(RuntimeError):
    """Raised when a protected Data Agent operation lacks its service credential."""


class DataAgentClient:
    """Cliente HTTP síncrono para comunicarse con el microservicio Data Agent."""

    def __init__(self, base_url: str, timeout: float = 60.0, service_token: str | None = None):
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout,
        )
        self._service_token = service_token.strip() if service_token else None

    def ensure_service_auth_configured(self) -> None:
        if not self._service_token:
            raise DataAgentConfigurationError(
                "Data Agent service authentication is not configured."
            )

    def submit_research_execution(
        self,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> httpx.Response:
        """Submit one durable contract-v1 research execution."""
        self.ensure_service_auth_configured()
        timeout = httpx.Timeout(connect=3.0, pool=2.0, read=5.0, write=5.0)
        response = self._client.post(
            "/v1/research-executions",
            json=payload,
            headers={
                "Authorization": f"Bearer {self._service_token}",
                "Idempotency-Key": idempotency_key,
            },
            timeout=timeout,
        )
        response.raise_for_status()
        return response

    def get_research_execution(self, execution_id: str) -> httpx.Response:
        """Fetch contract-v1 execution state for polling.

        Does not raise on HTTP error status; the caller maps 200/404/410/other
        outcomes to backend job/attempt transitions.
        """
        self.ensure_service_auth_configured()
        timeout = httpx.Timeout(connect=3.0, pool=2.0, read=5.0, write=5.0)
        return self._client.get(
            f"/v1/research-executions/{execution_id}",
            headers={"Authorization": f"Bearer {self._service_token}"},
            timeout=timeout,
        )

    def cancel_research_execution(self, execution_id: str) -> httpx.Response:
        """Request cancellation of a contract-v1 research execution (F5 T2).

        Mirrors ``get_research_execution``: Bearer service auth, no
        ``raise_for_status`` (the caller maps 202/200/404/401/503 outcomes to
        backend job transitions). The agent returns 202 with state
        ``cancellation_requested`` for a live execution, or 200 with the terminal
        snapshot when it already finished.
        """
        self.ensure_service_auth_configured()
        timeout = httpx.Timeout(connect=3.0, pool=2.0, read=5.0, write=5.0)
        return self._client.delete(
            f"/v1/research-executions/{execution_id}",
            headers={"Authorization": f"Bearer {self._service_token}"},
            timeout=timeout,
        )

    def submit_executor_execution(
        self,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> httpx.Response:
        """Submit one durable contract-v1 executor execution (F2 T4).

        Mirrors ``submit_research_execution``: Bearer service auth + Idempotency-Key
        (= execution UUID), same transport timeouts, ``raise_for_status`` on submit.
        """
        self.ensure_service_auth_configured()
        timeout = httpx.Timeout(connect=3.0, pool=2.0, read=5.0, write=5.0)
        response = self._client.post(
            "/v1/executor-executions",
            json=payload,
            headers={
                "Authorization": f"Bearer {self._service_token}",
                "Idempotency-Key": idempotency_key,
            },
            timeout=timeout,
        )
        response.raise_for_status()
        return response

    def get_executor_execution(self, execution_id: str) -> httpx.Response:
        """Fetch contract-v1 executor execution state for polling (F2 T4).

        Mirrors ``get_research_execution``: no ``raise_for_status`` (the executor runs
        ~6-10 min, so the poll tolerates slow/non-200 responses); the caller maps
        200/404/410/other outcomes to backend job/attempt transitions.
        """
        self.ensure_service_auth_configured()
        timeout = httpx.Timeout(connect=3.0, pool=2.0, read=5.0, write=5.0)
        return self._client.get(
            f"/v1/executor-executions/{execution_id}",
            headers={"Authorization": f"Bearer {self._service_token}"},
            timeout=timeout,
        )

    def create_plan(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = self._client.post("/tasks/plan", json=payload)
        response.raise_for_status()
        return response.json()

    def respond_to_intervention(
        self,
        intervention_id: str,
        thread_id: str,
        response: str,
    ) -> dict[str, Any]:
        result = self._client.post(
            f"/tasks/interventions/{intervention_id}/respond",
            json={"thread_id": thread_id, "response": response},
        )
        result.raise_for_status()
        return result.json()

    def get_thread_state(self, thread_id: str) -> dict[str, Any]:
        response = self._client.get(f"/tasks/threads/{thread_id}/state")
        response.raise_for_status()
        return response.json()

    def close(self) -> None:
        self._client.close()
