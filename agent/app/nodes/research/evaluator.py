
from app.graph.research.state import ResearchState
from app.nodes.research.candidate_scoring import rank_candidates, saturation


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

# Anti-hallucination citation rule (S3): evidence-backed findings must cite
# the evidence URLs supporting them; uncited claims are rejected.
CITATION_LIMITATION = "Se descartó una afirmación sin cita de evidencia."
MAX_CITED_URLS = 3


def _evidence_urls(items):
    """Sorted list of unique evidence url values (deterministic order)."""
    urls = []
    seen = set()
    for item in items:
        url = item.get("url")
        if url and url not in seen:
            seen.add(url)
            urls.append(url)
    return sorted(urls)


def _citation_suffix(urls):
    if not urls:
        return ""
    return " [Fuentes: " + ", ".join(urls[:MAX_CITED_URLS]) + "]"


def _apply_citation_safety_pass(claims):
    """Drop evidence-backed claims with no URL from the collected evidence.

    claims: list of (finding_text, backing_urls); backing_urls is None for
    absence findings (count == 0), which are exempt. Returns
    (kept_findings, discarded_count).
    """
    kept = []
    discarded = 0
    for text, backing_urls in claims:
        if backing_urls is None or any(url in text for url in backing_urls):
            kept.append(text)
        else:
            discarded += 1
    return kept, discarded


def evaluate_opportunity(state: ResearchState) -> dict:
    evidence = state.get("evidence", [])
    scores = []
    findings = []
    limitations = []
    # (finding_text, backing_urls) per finding; None backing = absence finding.
    claims = []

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

        # B2/S1 (additive): demand area rationale mentions the count of
        # demand_signal evidence items; no score formula change.
        if area == "demand":
            demand_signal_count = sum(
                1 for item in items if item.get("source_type") == "demand_signal"
            )
            if demand_signal_count > 0:
                rationale += f" Evidencias de señales de demanda: {demand_signal_count}."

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
            claims.append((findings[-1], None))
            limitations.append(
                f"Información insuficiente sobre {criterion}."
            )
        else:
            # Every evidence-backed claim cites its supporting evidence URLs.
            evidence_urls = _evidence_urls(items)
            citation = _citation_suffix(evidence_urls)
            if final_score < 4:
                findings.append(
                    f"La evidencia disponible para {criterion} "
                    "presenta baja cobertura o calidad." + citation
                )
                limitations.append(
                    f"Se necesita ampliar o mejorar la investigación "
                    f"sobre {criterion}."
                )
            else:
                findings.append(
                    f"El área {criterion} cuenta con {count} evidencias "
                    f"de {len(domains)} dominios diferentes." + citation
                )
            claims.append((findings[-1], evidence_urls))

    # Sellability scoring (B3) and saturation metric (B4): additive wiring.
    # The three area scores above are untouched.
    candidates = rank_candidates(evidence)
    saturation_result = saturation(evidence)
    top_scores = [candidate["sellability"] for candidate in candidates[:3]]
    vendabilidad_score = (
        round(sum(top_scores) / len(top_scores), 1) if top_scores else 0.0
    )
    candidate_marketplaces = {
        candidate["marketplace"] for candidate in candidates
    }
    # B7/S2 (additive): how many candidates are validated in 2+ marketplaces.
    multi_validated_count = sum(
        1 for candidate in candidates if candidate["multi_marketplace_validated"]
    )
    scores.append({
        "criterion": "vendabilidad",
        "score": vendabilidad_score,
        "rationale": (
            f"{len(candidates)} candidatos comerciales evaluados. "
            f"Saturación: {saturation_result['saturation_level']}. "
            f"{multi_validated_count}/{len(candidates)} candidatos validados en 2+ marketplaces."
        ),
        "evidence_count": len(candidates),
        "domains_count": len(candidate_marketplaces),
    })

    # Final safety pass: reject any evidence-backed finding that cites no URL
    # from the collected evidence (absence findings are exempt).
    findings, discarded = _apply_citation_safety_pass(claims)
    if discarded:
        limitations.append(CITATION_LIMITATION)

    limitations.append(
        "Los puntajes miden calidad y cobertura de investigación, "
        "no demanda comercial, ventas ni rentabilidad."
    )

    return {
        "scores": scores,
        "findings": findings,
        "limitations": limitations,
        "candidates": candidates,
    }
