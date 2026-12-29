"""S2 (odd/tasks/research-followups.md): application logging visibility.

The agent process only surfaced uvicorn/service INFO lines: app loggers
propagate to the root logger, which uvicorn leaves at WARNING, so worker INFO
lines (including the per-path survivors line) were emitted but invisible.
``configure_app_logging`` (app/main.py, import time) routes app loggers to
stdout at INFO under BOTH entry points: the uvicorn CLI import of app.main and
run_dev.py. Each check runs in a fresh subprocess so the assertion is the real
process-level behavior, not in-process pytest pollution (not flaky).
"""
import subprocess
import sys
from pathlib import Path

# agent/ (repo root of the app package), two levels up from tests/research/.
AGENT_DIR = Path(__file__).resolve().parents[2]

MARKER = "SURVIVORS_MARKER_XZ9"


def _run_python(code: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(AGENT_DIR),
        capture_output=True,
        timeout=180,
    )


def test_app_logger_info_reaches_stdout_via_app_main_import():
    """uvicorn entry point: importing app.main configures INFO->stdout."""
    result = _run_python(
        "import logging; import app.main;"
        f"logging.getLogger('app.nodes.research.worker').info('{MARKER}');"
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert MARKER in result.stdout.decode(errors="replace"), (
        "app logger INFO not visible on stdout after importing app.main; "
        f"stderr: {result.stderr.decode(errors='replace')[:500]}"
    )


def test_app_logger_info_reaches_stdout_via_run_dev_import():
    """run_dev.py entry point: importing run_dev configures INFO->stdout."""
    result = _run_python(
        "import logging; import run_dev;"
        f"logging.getLogger('app.nodes.research.worker').info('{MARKER}');"
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert MARKER in result.stdout.decode(errors="replace"), (
        "app logger INFO not visible on stdout after importing run_dev; "
        f"stderr: {result.stderr.decode(errors='replace')[:500]}"
    )


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])