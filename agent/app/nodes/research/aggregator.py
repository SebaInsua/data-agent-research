
from app.graph.research.state import ResearchState
from app.schemas.research import RESEARCH_AREAS
from app.services.research.url_dedup import normalized_url_key


# S4 (research-wave-3 T7): deterministic per-area evidence cap. Rationale for
# 40: each query contributes at most 10 results and a market_validation runs
# 3 areas with several queries each, so 40 leaves every realistically fed
# area intact while bounding the report/candidate noise that unbounded
# evidence produces for broad markets (audit D10). Applied here, in the
# aggregator, before scoring: the graph runs worker -> aggregate_evidence ->
# evaluate_opportunity.
MAX_EVIDENCE_PER_AREA = 40

_CONFIDENCE_RANK = {"high": 0, "medium": 1, "low": 2}


def _content_key(item: dict) -> str:
    """Normalized title + observation key for content-based dedup."""
    title = " ".join(item.get("title", "").split()).lower()
    observation = " ".join(item.get("observation", "").split()).lower()
    return f"{title}|{observation}"


def _evidence_cap_key(item: dict) -> tuple:
    """Deterministic cap ranking: confidence high>medium>low (unknown last),
    then search_score descending, then normalized url key ascending."""
    rank = _CONFIDENCE_RANK.get(item.get("confidence"), len(_CONFIDENCE_RANK))
    try:
        score = float(item.get("search_score") or 0)
    except (TypeError, ValueError):
        score = 0.0
    return (rank, -score, normalized_url_key(item.get("url", "")))


def _apply_area_cap(evidence: list, areas) -> list:
    """Drop evidence beyond MAX_EVIDENCE_PER_AREA per known area.

    Items that fit under the cap are never dropped or reordered; when an area
    exceeds the cap, only the documented ranking decides which items survive.
    Items whose area is outside the known vocabulary are left untouched.
    """
    drop: set[int] = set()
    for area in areas:
        indices = [i for i, item in enumerate(evidence) if item.get("area") == area]
        if len(indices) > MAX_EVIDENCE_PER_AREA:
            ranked = sorted(indices, key=lambda i: _evidence_cap_key(evidence[i]))
            drop.update(ranked[MAX_EVIDENCE_PER_AREA:])
    if not drop:
        return evidence
    return [item for i, item in enumerate(evidence) if i not in drop]


def aggregate_evidence(state: ResearchState) -> dict:
    unique: dict[str, dict] = {}
    content_seen: set[str] = set()

    for item in state.get("evidence", []):
        # S4 (research-wave-1 T2): same shared normalized key as the worker,
        # adapter and merge_evidence.
        url_key = normalized_url_key(item.get("url", ""))
        content_key = _content_key(item)

        if url_key and url_key in unique:
            continue
        if content_key in content_seen:
            continue

        if url_key:
            unique[url_key] = item
        content_seen.add(content_key)

    evidence = list(unique.values())

    research_type = state.get("research_type") or "market_validation"
    areas = RESEARCH_AREAS.get(research_type, RESEARCH_AREAS["market_validation"])

    # S4 (research-wave-3 T7): cap per area before scoring and before the
    # limitation counts, so downstream consumers see the bounded evidence.
    evidence = _apply_area_cap(evidence, areas)

    limitations = []

    for area in areas:
        count = sum(
            1 for item in evidence
            if item.get("area") == area
        )

        if count == 0:
            limitations.append(
                f"No se obtuvieron evidencias para el área: {area}."
            )

    if len(evidence) < 5:
        limitations.append(
            "La cantidad de resultados es baja; "
            "no permite concluir que exista demanda comercial."
        )

    discarded = state.get("discarded", {})
    total_discarded = sum(discarded.values())

    if total_discarded > 0:
        limitations.append(
            f"El filtro descartó {total_discarded} resultados: "
            f"{discarded}."
        )

    return {
        "evidence": evidence,
        "limitations": limitations,
    }
