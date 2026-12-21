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