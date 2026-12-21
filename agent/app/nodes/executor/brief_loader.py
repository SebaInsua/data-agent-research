from app.graph.executor.state import ExecutorState


REQUIRED_BRIEF_KEYS = ("concept", "mvp_scope")


def brief_loader(state: ExecutorState) -> dict:
    """Validate the executor brief. Fail honestly when it is unusable.

    The executor never fabricates a product from a missing or malformed brief.
    """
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