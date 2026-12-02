
from app.graph.research.state import ResearchState


def aggregate_evidence(state: ResearchState) -> dict:
    unique: dict[str, dict] = {}

    for item in state.get("evidence", []):
        key = item.get("url", "").split("#", 1)[0].rstrip("/").lower()

        if key and key not in unique:
            unique[key] = item

    evidence = list(unique.values())
    limitations = []

    for area in ("demand", "competitors", "problems"):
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
