from datetime import datetime
from typing import Annotated, Any, TypedDict
import operator


class ExecutorState(TypedDict, total=False):
    """State of the executor graph (frontend → data agent → ejecutor).

    The executor consumes the executor_brief produced by research and generates
    a digital product (spec + generated content). See odd/tasks/executor-agent.md.
    """

    executor_id: str
    thread_id: str
    brief: dict[str, Any]
    spec: dict[str, Any]
    sections: list[dict[str, Any]]
    product: dict[str, Any]
    errors: Annotated[list[str], operator.add]
    warnings: list[str]
    status: str
    started_at: datetime


def report_node_progress(config, node_name: str) -> None:
    """Best-effort progress report: records ``node_name`` as the active graph node.

    S3 (odd/tasks/executor-high-impact.md): the worker injects a ``progress_reporter``
    callable through ``config.configurable`` (the same injection channel as T2's
    ``lifecycle_check``); each executor node calls this helper at its start with its
    own name. The reporter persists via ExecutorExecutionStore.update_progress
    (fencing-checked). Best-effort contract (mirror of research): a failed progress
    write — or no reporter at all — must never interrupt the execution, so every
    failure is swallowed here.
    """
    if not config:
        return
    reporter = (config.get("configurable") or {}).get("progress_reporter")
    if reporter is None:
        return
    try:
        reporter(node_name)
    except Exception:
        # Progress is best-effort; never interrupt the executor run.
        pass