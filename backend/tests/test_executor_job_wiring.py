"""Wiring test: the backend app must expose the executor_jobs router.

Behavior-based (not structural): this FastAPI version keeps included routers
wrapped (_IncludedRouter), so route paths are not flattened on ``app.routes``.
Hitting the executor surface without credentials must yield 401 via HTTPBearer —
proof the router is registered on the main app and its auth dependency is active.
"""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


EXECUTOR_BRIEF = {"concept": {"title_stem": "x"}, "mvp_scope": {"format": "pdf"}}


def test_executor_jobs_surface_is_registered_and_protected():
    """Unauthenticated requests to the executor surface must 401 (router registered)."""
    client = TestClient(app)
    conversation_id = str(uuid4())
    job_id = str(uuid4())

    post = client.post(
        "/executor-jobs",
        json={"conversation_id": conversation_id, "executor_brief": EXECUTOR_BRIEF},
    )
    assert post.status_code == 401, f"POST /executor-jobs expected 401, got {post.status_code}: {post.text}"

    listing = client.get(f"/executor-jobs?conversation_id={conversation_id}")
    assert listing.status_code == 401, f"GET /executor-jobs expected 401, got {listing.status_code}: {listing.text}"

    status = client.get(f"/executor-jobs/{job_id}")
    assert status.status_code == 401, f"GET /executor-jobs/{{job_id}} expected 401, got {status.status_code}: {status.text}"

    decisions = client.get(f"/executor-jobs/{job_id}/decisions")
    assert decisions.status_code == 401, f"GET /executor-jobs/{{job_id}}/decisions expected 401, got {decisions.status_code}: {decisions.text}"