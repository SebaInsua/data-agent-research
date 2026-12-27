"""S12 (odd/tasks/executor-quality-wave-2.md): backend startup re-sweep tests.

The per-job poller is a daemon thread, so a backend restart leaves every
in-flight job without a poller; lazy sync on GET was the only recovery path,
and a job nobody queries stayed 'executing' forever. ``recover_unresolved_executor_jobs``
re-syncs each unresolved attempt's job against the Agent once at startup, and
``_start_executor_startup_recovery`` (backend main) runs it in a background
daemon thread so startup never waits on the Agent.
"""

from unittest.mock import MagicMock
from uuid import uuid4

from app import main as backend_main
from app.services import executor_job_service


def _patch_attempts(monkeypatch, attempts):
    monkeypatch.setattr(
        executor_job_service, "get_unresolved_attempts", lambda pool: attempts
    )


class TestRecoverUnresolvedExecutorJobs:
    def test_recover_syncs_each_unresolved_job_once(self, monkeypatch):
        """Every unresolved attempt's job is synced exactly once (attempts of the
        same job collapse to one sync; sync resolves the job's latest attempt)."""
        job_a, job_b = uuid4(), uuid4()
        attempts = [
            {"attempt_id": uuid4(), "job_id": job_a, "attempt_no": 1, "status": "running"},
            {"attempt_id": uuid4(), "job_id": job_a, "attempt_no": 2, "status": "outcome_unknown"},
            {"attempt_id": uuid4(), "job_id": job_b, "attempt_no": 1, "status": "running"},
        ]
        _patch_attempts(monkeypatch, attempts)

        synced = []
        monkeypatch.setattr(
            executor_job_service, "sync_executor_job_with_agent",
            lambda pool, client, job_id: synced.append(job_id) or {"id": job_id},
        )
        client = MagicMock()

        count = executor_job_service.recover_unresolved_executor_jobs(object(), client)

        assert synced == [job_a, job_b]
        assert count == 2

    def test_recover_isolates_per_job_failures(self, monkeypatch):
        """A sync failure for one job is logged and skipped; the sweep continues
        and the count reflects only the jobs actually synced."""
        job_bad, job_good = uuid4(), uuid4()
        attempts = [
            {"attempt_id": uuid4(), "job_id": job_bad, "attempt_no": 1, "status": "running"},
            {"attempt_id": uuid4(), "job_id": job_good, "attempt_no": 1, "status": "outcome_unknown"},
        ]
        _patch_attempts(monkeypatch, attempts)

        def _sync(pool, client, job_id):
            if job_id == job_bad:
                raise RuntimeError("agent down for this job")
            return {"id": job_id}

        monkeypatch.setattr(executor_job_service, "sync_executor_job_with_agent", _sync)

        count = executor_job_service.recover_unresolved_executor_jobs(object(), MagicMock())

        assert count == 1

    def test_recover_with_no_unresolved_attempts_returns_zero(self, monkeypatch):
        _patch_attempts(monkeypatch, [])

        synced = []
        monkeypatch.setattr(
            executor_job_service, "sync_executor_job_with_agent",
            lambda pool, client, job_id: synced.append(job_id),
        )

        count = executor_job_service.recover_unresolved_executor_jobs(object(), MagicMock())

        assert count == 0
        assert synced == []


def test_startup_recovery_sweep_runs_in_background_thread(monkeypatch):
    """Wiring: the backend startup hook spawns a daemon thread that re-syncs
    unresolved attempts; the sweep must not block or crash startup."""
    calls = []
    monkeypatch.setattr(
        backend_main, "recover_unresolved_executor_jobs",
        lambda pool, client: calls.append((pool, client)) or 0,
    )

    pool = object()
    client = MagicMock()
    thread = backend_main._start_executor_startup_recovery(pool, client)
    thread.join(timeout=5)

    assert calls == [(pool, client)]
    assert thread.daemon is True
    assert not thread.is_alive()