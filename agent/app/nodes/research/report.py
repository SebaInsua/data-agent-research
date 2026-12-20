
from app.graph.research.state import ResearchState
from app.services.research.executor_brief import build_executor_brief


def generate_report(state: ResearchState) -> dict:
    evidence = state.get("evidence", [])
    errors = state.get("errors", [])
    limitations = list(state.get("limitations", []))
    discarded = state.get("discarded", {})

    areas = ("demand", "competitors", "problems")

    missing_areas = [
        area for area in areas
        if not any(item.get("area") == area for item in evidence)
    ]

    if errors:
        limitations.append(
            f"Se produjeron {len(errors)} errores durante las búsquedas."
        )

    if len(evidence) < 5:
        limitations.append(
            "La cantidad de evidencias es insuficiente para "
            "extraer conclusiones sólidas."
        )

    if missing_areas:
        limitations.append(
            f"Faltan evidencias para las áreas: {', '.join(missing_areas)}."
        )

    if not evidence:
        status = "insufficient_evidence"
        if errors:
            summary = (
                "La búsqueda no pudo completarse: el proveedor de búsqueda "
                "falló. Revisá el proveedor (por ejemplo SearXNG) antes de "
                "reintentar."
            )
        else:
            summary = (
                "La investigación no obtuvo resultados suficientes "
                "para evaluar la oportunidad."
            )
    elif errors or missing_areas or len(evidence) < 5:
        status = "completed_with_warnings"
        summary = (
            f"Investigación preliminar con {len(evidence)} evidencias. "
            "Existen limitaciones que requieren revisión."
        )
    else:
        status = "completed"
        summary = (
            f"Investigación exploratoria completada con "
            f"{len(evidence)} evidencias. "
            "Los resultados requieren validación comercial."
        )

    report = {
        "research_id": state["research_id"],
        "market": state["market"],
        "target_segment": state["target_segment"],
        "objective": state["objective"],
        "status": status,
        "executive_summary": summary,
        "evidence_count": len(evidence),
        "discarded": discarded,
        "discarded_count": sum(discarded.values()),
        "scores": state.get("scores", []),
        "findings": state.get("findings", []),
        "candidates": state.get("candidates", []),
        "limitations": list(dict.fromkeys(limitations)),
        "evidence": evidence,
    }

    # Fase 4 / R2 (additive): executor handoff brief derived from the ranked
    # candidates and measured evidence. Lives inside the report dict; no new
    # state key (avoids the LangGraph undeclared-key drop).
    report["executor_brief"] = build_executor_brief(report)

    prior = state.get("prior_research")
    if prior:
        # Continuation: conserve previous findings marked as previous and keep
        # the new findings differentiated.
        report["prior_findings"] = prior.get("findings") or []
        report["continuation"] = {
            "previous_job_id": prior.get("previous_job_id"),
            "prior_evidence_count": prior.get("evidence_count"),
        }

    return {
        "report": report,
        "status": status,
    }
