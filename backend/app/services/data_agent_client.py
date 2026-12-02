from typing import Any

import httpx


class DataAgentClient:
    """Cliente HTTP síncrono para comunicarse con el microservicio Data Agent."""

    def __init__(self, base_url: str, timeout: float = 60.0):
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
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
