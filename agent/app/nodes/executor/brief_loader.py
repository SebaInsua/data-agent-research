from langchain_core.runnables import RunnableConfig

from app.graph.executor.state import ExecutorState, report_node_progress


REQUIRED_BRIEF_KEYS = ("concept", "mvp_scope")


def brief_loader(state: ExecutorState, config: RunnableConfig | None = None) -> dict:
    """Validate the executor brief. Fail honestly when it is unusable.

    The executor never fabricates a product from a missing or malformed brief.

    S3 (odd/tasks/executor-high-impact.md): records itself as current_node at start
    via the injected progress_reporter (best-effort; never interrupts the run).
    """
    report_node_progress(config, "brief_loader")
    brief = state.get("brief") or {}

    problems = []
    for key in REQUIRED_BRIEF_KEYS:
        if not isinstance(brief.get(key), dict):
            problems.append(key)

    concept = brief.get("concept") or {}
    if not concept.get("title_stem"):
        problems.append("concept.title_stem")

    if problems:
        return {
            "status": "failed",
            "errors": [
                f"brief inválido: faltan o son inválidos: {', '.join(problems)}"
            ],
        }

    return {
        "status": "running",
        "warnings": brief.get("warnings") or [],
    }