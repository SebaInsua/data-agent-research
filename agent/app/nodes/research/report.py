
from app.graph.research.state import ResearchState
from app.nodes.research.candidate_scoring import (
    candidate_is_relevant,
    demand_signals,
    rank_candidates,
    relevance_terms,
    saturation,
)
from app.schemas.research import RESEARCH_AREAS
from app.services.research.executor_brief import build_executor_brief


# Niche ranking (niche_discovery / S1): keep the top-N niches by
# sellability/profitability. Niches without commercial evidence are ranked on
# evidence support only and capped below the sellability range (no sales are
# ever fabricated).
NICHE_RANKING_TOP_N = 5
EVIDENCE_SUPPORT_CAP = 4.0

# resource_request (research-human-in-the-loop S1): structured ask for the
# material the user must paste to cover significant gaps. Text-only MVP:
# suggested_format is always "texto" (zip flow deferred, no OCR in pipeline).
AREA_LABELS = {
    "demand": "demanda",
    "competitors": "competencia",
    "problems": "problemas",
    "competition": "competencia",
    "commercial": "comercial",
}


def _build_resource_request(evidence, missing_areas):
    """Structured gap list for the user; empty when gaps are not significant.

    One item per missing evidence area; when every area has evidence but the
    total is too thin for solid conclusions, one additional item is emitted.
    """
    items = []
    for area in missing_areas:
        label = AREA_LABELS.get(area, area)
        items.append({
            "what": f"Evidencias sobre {label}",
            "why": f"No se encontraron evidencias para el área {label}.",
            "suggested_format": "texto",
        })
    if not missing_areas and 0 < len(evidence) < 5:
        items.append({
            "what": "Evidencias adicionales",
            "why": (
                "La cantidad de evidencias es insuficiente para "
                "extraer conclusiones sólidas."
            ),
            "suggested_format": "texto",
        })
    return {"items": items}


def _attributed_evidence(evidence, tasks):
    """Evidence items produced by one niche's tasks.

    S2.1 (research-pipeline-strategies): primary match is the birth tag —
    ``item["niche_id"] == task niche`` (the worker stamps both SearXNG and
    connector evidence with it). An item tagged for a DIFFERENT niche is
    never attributed here, even if its search_query collides. Legacy fallback:
    items without a niche tag match ``search_query == str(task["queries"])``
    (search-path evidence from before tagging existed).
    """
    if not tasks:
        return []
    niche_ids = {task.get("niche") for task in tasks if task.get("niche")}
    query_strings = {str(task["queries"]) for task in tasks}
    attributed = []
    for item in evidence:
        item_niche = item.get("niche_id")
        if item_niche:
            if item_niche in niche_ids:
                attributed.append(item)
        elif item.get("search_query") in query_strings:
            attributed.append(item)
    return attributed


def _build_niche_ranking(state):
    """Rank candidate niches by sellability/profitability (reuses candidate_scoring).

    Per niche: demand and competition signals, price/economics from the best
    commercial candidate, and one suggested digital product from the catalog.
    Deterministic: sorted by score desc, then niche name asc.
    """
    catalog = state.get("niche_catalog") or []
    plan = state.get("research_plan") or []
    evidence = state.get("evidence", [])

    tasks_by_niche = {}
    for task in plan:
        niche = task.get("niche")
        if niche:
            tasks_by_niche.setdefault(niche, []).append(task)

    entries = []
    for entry in catalog:
        niche = entry["niche"]
        items = _attributed_evidence(evidence, tasks_by_niche.get(niche, []))

        saturation_result = saturation(items)
        demand_signal = demand_signals(items)
        reported_signal = demand_signal
        if demand_signal["provenance"] != "real":
            # S3 (research-pipeline-quality): down connectors must not be
            # reported as a 0.0 demand signal; no value is presented and the
            # provenance states why (degraded/unavailable).
            reported_signal = {**demand_signal, "value": None}
        # S2 (research-pipeline-quality): drop candidates unrelated to the
        # request before ranking, so junk ("prime video", generic calendars)
        # never drives the niche's best/economics. market_validation stays
        # untouched: the filter is niche-path only.
        terms = relevance_terms(
            niche, state.get("market"), state.get("target_segment")
        )
        candidates = [
            candidate for candidate in rank_candidates(items)
            if candidate_is_relevant(candidate, terms)
        ]
        best = candidates[0] if candidates else None

        demand_count = sum(
            1 for item in items if item.get("area") == "demand"
        )
        commercial_count = sum(
            1 for item in items if item.get("area") == "commercial"
        )

        if best is not None:
            # Reused composite sellability from candidate_scoring (0-10).
            score = best["sellability"]
            score_basis = "sellability"
        else:
            # No commercial evidence: rank on evidence support only, capped
            # (nothing about sales is fabricated).
            score = min(
                EVIDENCE_SUPPORT_CAP,
                round(demand_count * 1.0 + commercial_count * 2.0, 1),
            )
            score_basis = "evidence_support"

        entries.append({
            "rank": 0,
            "niche": niche,
            "score": score,
            "score_basis": score_basis,
            "suggested_product": entry.get("suggested_product"),
            "demand": {
                "evidence_count": demand_count,
                "signal": reported_signal,
            },
            "competition": {
                "evidence_count": sum(
                    1 for item in items if item.get("area") == "competition"
                ),
                "competition_index": saturation_result["competition_index"],
                "saturation_level": saturation_result["saturation_level"],
            },
            "price": best["price"] if best else None,
            "currency": best["currency"] if best else None,
            "economics": best["economics"] if best else None,
            "evidence_count": len(items),
        })

    entries.sort(key=lambda item: (-item["score"], item["niche"]))
    top = entries[:NICHE_RANKING_TOP_N]
    for rank, entry in enumerate(top, start=1):
        entry["rank"] = rank
    return top


def generate_report(state: ResearchState) -> dict:
    evidence = state.get("evidence", [])
    errors = state.get("errors", [])
    limitations = list(state.get("limitations", []))
    discarded = state.get("discarded", {})

    research_type = state.get("research_type") or "market_validation"
    areas = RESEARCH_AREAS.get(research_type, RESEARCH_AREAS["market_validation"])

    missing_areas = [
        area for area in areas
        if not any(item.get("area") == area for item in evidence)
    ]

    # resource_request (research-human-in-the-loop S1): user-pasted material on
    # continuation runs covers the gaps — no request is emitted and the material
    # lands in the report so the complement run regenerates with it.
    user_material = None
    prior_state = state.get("prior_research")
    if isinstance(prior_state, dict):
        material = prior_state.get("user_material")
        if isinstance(material, str) and material.strip():
            user_material = material.strip()

    resource_request = (
        {"items": []}
        if user_material is not None
        else _build_resource_request(evidence, missing_areas)
    )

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

    # Niche discovery (S1, additive): ranked niche opportunities computed
    # before the report dict so an honesty limitation lands in limitations.
    # Only for research_type == "niche_discovery" (S4: market_validation
    # reports keep their exact pre-change keys).
    niche_ranking = None
    if research_type == "niche_discovery":
        niche_ranking = _build_niche_ranking(state)
        without_commercial = [
            entry["niche"] for entry in niche_ranking
            if entry["score_basis"] != "sellability"
        ]
        if without_commercial:
            limitations.append(
                "Nichos sin evidencia comercial rankeados por soporte de "
                "evidencia (sin ventas observadas)."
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
        # S2.3 (research-pipeline-strategies, shared): query-plan
        # traceability — the generated plan (area/niche/queries) travels
        # inside the report blob (free-form, no backend migration).
        "query_plan": [
            {
                "area": task.get("area"),
                "niche": task.get("niche"),
                "queries": task.get("queries"),
            }
            for task in (state.get("research_plan") or [])
            if isinstance(task, dict)
        ],
        # Additive (research-human-in-the-loop S1): structured gap ask; the
        # backend maps a non-empty items list to job status needs_clarification.
        "resource_request": resource_request,
    }

    if user_material is not None:
        report["user_material"] = user_material

    # Fase 4 / R2 (additive): executor handoff brief derived from the ranked
    # candidates and measured evidence. Lives inside the report dict; no new
    # state key (avoids the LangGraph undeclared-key drop).
    # Wave 1 T4 (S1): the brief's concept pick is relevance-filtered with a
    # fallback warning, and niche_discovery seeds it from the rank-1 niche
    # entry (passed explicitly; the report dict keeps its exact keys).
    report["executor_brief"] = build_executor_brief(
        report, niche_ranking=niche_ranking
    )

    if niche_ranking is not None:
        report["niche_ranking"] = niche_ranking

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
