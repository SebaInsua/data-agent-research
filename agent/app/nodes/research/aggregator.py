
from app.graph.research.state import ResearchState
from app.schemas.research import RESEARCH_AREAS
from app.services.research.url_dedup import normalized_url_key


def _content_key(item: dict) -> str:
    """Normalized title + observation key for content-based dedup."""
    title = " ".join(item.get("title", "").split()).lower()
    observation = " ".join(item.get("observation", "").split()).lower()
    return f"{title}|{observation}"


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
    limitations = []

    research_type = state.get("research_type") or "market_validation"
    areas = RESEARCH_AREAS.get(research_type, RESEARCH_AREAS["market_validation"])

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
