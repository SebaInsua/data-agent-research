from app.graph.executor.state import ExecutorState


def assemble_product(state: ExecutorState) -> dict:
    """Combine spec + generated content into the immutable product artifact."""
    spec = state.get("spec") or {}
    sections = state.get("sections") or []
    errors = state.get("errors") or []

    product = {
        "spec": spec,
        "content": sections,
        "metadata": {
            "executor_id": state.get("executor_id"),
            "generated_sections": len(sections),
        },
        "provenance": {
            "spec": "derived",
            "outline": spec.get("outline_source"),
            "content": "generated",
            "brief_provenance": spec.get("provenance"),
        },
        "warnings": state.get("warnings") or [],
        "errors": errors,
    }

    # Honest outcome: no generated content means no product was delivered.
    status = "succeeded" if sections else "failed"
    return {"product": product, "status": status}