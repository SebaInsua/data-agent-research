
from app.graph.research.state import ResearchState


AREAS = {
    "demanda": "demand",
    "competencia": "competitors",
    "problemas": "problems",
}

CONFIDENCE_WEIGHTS = {
    "high": 1.0,
    "medium": 0.6,
    "low": 0.25,
}


def evaluate_opportunity(state: ResearchState) -> dict:
    evidence = state.get("evidence", [])
    scores = []
    findings = []
    limitations = []

    for criterion, area in AREAS.items():
        items = [
            item for item in evidence
            if item.get("area") == area
        ]

        count = len(items)
        domains = {
            item.get("source")
            for item in items
            if item.get("source")
        }

        confidence_values = [
            CONFIDENCE_WEIGHTS.get(
                item.get("confidence", "low"), 0.25
            )
            for item in items
        ]

        average_confidence = (
            sum(confidence_values) / len(confidence_values)
            if confidence_values else 0
        )

        geographic_matches = sum(
            1 for item in items
            if item.get("geo_relevance") == "target_market"
        )

        # Cobertura: cantidad de evidencias y diversidad de fuentes.
        coverage_score = min(
            10,
            count * 0.5 + len(domains) * 0.5
        )

        # Calidad: confianza asignada y pertinencia geográfica.
        geographic_ratio = (
            geographic_matches / count if count else 0
        )

        quality_score = (
            average_confidence * 7
            + geographic_ratio * 3
        )

        final_score = round(
            coverage_score * 0.4 + quality_score * 0.6,
            1,
        )

        # Construir rationale con mención a ausencia de datos comerciales de ventas
        if count > 0:
            # Verificar si hay datos de ventas en la evidencia del área
            has_sales_data = any(
                item.get("evidence_type") == "commercial"
                for item in items
            )
            
            if has_sales_data:
                rationale = (
                    f"{count} evidencias de {len(domains)} dominios. "
                    f"Confianza promedio: {average_confidence:.2f}. "
                    f"Cobertura geográfica: "
                    f"{geographic_matches}/{count}. Se encontraron datos comerciales."
                )
            else:
                rationale = (
                    f"{count} evidencias de {len(domains)} dominios. "
                    f"Confianza promedio: {average_confidence:.2f}. "
                    f"Cobertura geográfica: "
                    f"{geographic_matches}/{count}. No se encontraron datos comerciales."
                )
        else:
            rationale = (
                f"No se encontraron evidencias para {criterion}."
            )

        scores.append({
            "criterion": criterion,
            "score": final_score,
            "rationale": rationale,
            "evidence_count": count,
            "domains_count": len(domains),
        })

        if count == 0:
            findings.append(
                f"No se encontraron evidencias para {criterion}."
            )
            limitations.append(
                f"Información insuficiente sobre {criterion}."
            )
        elif final_score < 4:
            findings.append(
                f"La evidencia disponible para {criterion} "
                "presenta baja cobertura o calidad."
            )
            limitations.append(
                f"Se necesita ampliar o mejorar la investigación "
                f"sobre {criterion}."
            )
        else:
            findings.append(
                f"El área {criterion} cuenta con {count} evidencias "
                f"de {len(domains)} dominios diferentes."
            )

    limitations.append(
        "Los puntajes miden calidad y cobertura de investigación, "
        "no demanda comercial, ventas ni rentabilidad."
    )

    return {
        "scores": scores,
        "findings": findings,
        "limitations": limitations,
    }
