
import unicodedata

from app.graph.research.state import ResearchState
from app.nodes.research.candidate_scoring import (
    candidate_is_relevant,
    demand_signals,
    rank_candidates,
    relevance_terms,
    saturation,
)


AREAS = {
    "demanda": "demand",
    "competencia": "competitors",
    "problemas": "problems",
}

# Generalized area vocabulary for niche_discovery (additive; market_validation
# keeps AREAS untouched — existing areas are not renamed).
NICHE_AREAS = {
    "demanda": "demand",
    "competencia": "competition",
    "comercial": "commercial",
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


# Candidate history re-weighting (B6b): a rejected prior decision penalizes
# matching candidates by × 0.7 sellability per matching rejected decision.
REJECTION_PENALTY_FACTOR = 0.7


def _normalize_match_token(text):
    """Lowercase, strip accents/punctuation for case/accent-insensitive matching."""
    decomposed = unicodedata.normalize("NFD", (text or "").lower())
    without_marks = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    collapsed = "".join(
        char for char in without_marks if char.isalnum() or char.isspace()
    )
    return " ".join(collapsed.split())


def _matches_rejection(candidate, token):
    """True when the candidate matches a rejected market token: title_stem
    containment or marketplace equality (both case/accent-insensitive)."""
    if not token:
        return False
    stem = _normalize_match_token(candidate.get("title_stem"))
    if token in stem:
        return True
    marketplace = _normalize_match_token(candidate.get("marketplace"))
    return bool(marketplace) and marketplace == token


def _observed_sales_count(item):
    """Wave 6 T5 (research-wave-6 S1): observed sales count of an evidence
    item — from attached LLM facts first, then the commercial metadata
    bucket. None when nothing is observed (bool excluded, negative rejected).
    """
    facts = item.get("facts")
    if isinstance(facts, dict):
        value = facts.get("sales_count")
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    metadata = item.get("source_metadata")
    if isinstance(metadata, dict):
        nested = metadata.get("commercial")
        bucket = nested if isinstance(nested, dict) else metadata
        value = bucket.get("sales_count")
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return None


def _apply_prior_decision_penalties(candidates, prior_decisions):
    """Re-weight candidates from prior review decisions (B6b, additive).

    Only rejected decisions with a non-null market token penalize: each
    matching candidate gets sellability × 0.7 (rounded to 0.1, clamped 0-10)
    per matching rejected decision, applied sequentially in decision order.
    Approved decisions add no penalty. Absent/empty decisions leave candidates
    unchanged (backward compatible, deterministic).

    Returns (candidates, matched_markets) where matched_markets is the unique
    list of raw market tokens that penalized at least one candidate, in
    decision order (for the rationale clause).
    """
    if not prior_decisions:
        return candidates, []

    matched_markets = []
    for decision in prior_decisions:
        if not isinstance(decision, dict) or decision.get("decision") != "rejected":
            continue
        market = decision.get("market")
        if not isinstance(market, str) or not market.strip():
            continue
        token = _normalize_match_token(market)
        if not token:
            continue
        penalized_any = False
        for candidate in candidates:
            if _matches_rejection(candidate, token):
                base = candidate.get("sellability") or 0
                penalized = max(0.0, min(10.0, base * REJECTION_PENALTY_FACTOR))
                candidate["sellability"] = round(penalized, 1)
                penalized_any = True
        if penalized_any:
            matched_markets.append(market.strip())

    unique_markets = []
    for market in matched_markets:
        if market not in unique_markets:
            unique_markets.append(market)
    return candidates, unique_markets


def _apply_validation_feedback(candidates, outcomes):
    """Annotate candidates from real post-publish validation outcomes (R7 loop,
    T3/S4, additive annotation-only).

    ANNOTATION-ONLY: the sellability formula and the ranking are untouched —
    no pinned number shifts. Candidates are matched to outcomes on normalized
    (marketplace, title_stem) via _normalize_match_token (case/accent
    insensitive); both parts must match. An outcome with outcome_sales present
    and > 0 annotates {recorded_sales, recorded_revenue, signal:
    "validated_demand", provenance: "real"}; outcome_sales == 0 annotates
    {signal: "no_observed_demand", provenance: "real"}. Outcomes with
    outcome_sales None (recorded before any observation) annotate nothing.
    Absent/empty outcomes leave candidates unchanged (backward compatible).

    Declared boundary: outcomes arrive conversation-scoped and only on
    continuation runs (PUSH precedent of prior_decisions); cross-conversation
    and cross-run matching is out of scope.
    """
    if not outcomes:
        return candidates

    outcomes_by_key = {}
    for outcome in outcomes:
        if not isinstance(outcome, dict):
            continue
        marketplace = _normalize_match_token(outcome.get("marketplace"))
        title_stem = _normalize_match_token(outcome.get("title_stem"))
        if not marketplace or not title_stem:
            continue
        key = (marketplace, title_stem)
        if key not in outcomes_by_key:
            # Outcomes arrive newest-first: keep the freshest observation.
            outcomes_by_key[key] = outcome

    for candidate in candidates:
        key = (
            _normalize_match_token(candidate.get("marketplace")),
            _normalize_match_token(candidate.get("title_stem")),
        )
        outcome = outcomes_by_key.get(key)
        if outcome is None:
            continue
        outcome_sales = outcome.get("outcome_sales")
        if isinstance(outcome_sales, bool) or not isinstance(outcome_sales, int):
            continue  # No observable sales yet: nothing to annotate, nothing fabricated.
        if outcome_sales > 0:
            candidate["validation_feedback"] = {
                "recorded_sales": outcome_sales,
                "recorded_revenue": outcome.get("outcome_revenue"),
                "signal": "validated_demand",
                "provenance": "real",
            }
        else:
            candidate["validation_feedback"] = {
                "signal": "no_observed_demand",
                "provenance": "real",
            }

    return candidates


def evaluate_opportunity(state: ResearchState) -> dict:
    evidence = state.get("evidence", [])
    scores = []
    findings = []
    limitations = []
    # (finding_text, backing_urls) per finding; None backing = absence finding.
    claims = []

    area_criteria = (
        NICHE_AREAS
        if (state.get("research_type") or "market_validation") == "niche_discovery"
        else AREAS
    )

    for criterion, area in area_criteria.items():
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
        # When the request specifies no geography the worker never tags
        # geo_relevance, so geographic coverage was not measured: charge no
        # points for it and renormalize the quality band on confidence alone.
        geography_specified = bool(state.get("geography"))

        geographic_ratio = (
            geographic_matches / count if count else 0
        )

        if geography_specified:
            quality_score = (
                average_confidence * 7
                + geographic_ratio * 3
            )
        else:
            quality_score = average_confidence * 10

        if geography_specified:
            coverage_text = (
                f"Cobertura geográfica: {geographic_matches}/{count}."
            )
        else:
            coverage_text = (
                "Cobertura geográfica no medida (geografía no "
                "especificada en el request)."
            )

        final_score = round(
            coverage_score * 0.4 + quality_score * 0.6,
            1,
        )

        # Construir rationale con mención a ausencia de datos comerciales de ventas
        if count > 0:
            # Verificar si hay ventas OBSERVADAS en la evidencia comercial del
            # área: sales_count de facts extraídos de páginas de producto o
            # del bucket comercial (wave 6 T5: evidencia-hechos, no basta con
            # que exista evidencia comercial).
            has_sales_data = any(
                item.get("evidence_type") == "commercial"
                and _observed_sales_count(item) is not None
                for item in items
            )
            
            if has_sales_data:
                rationale = (
                    f"{count} evidencias de {len(domains)} dominios. "
                    f"Confianza promedio: {average_confidence:.2f}. "
                    f"{coverage_text} Se encontraron datos comerciales."
                )
            else:
                rationale = (
                    f"{count} evidencias de {len(domains)} dominios. "
                    f"Confianza promedio: {average_confidence:.2f}. "
                    f"{coverage_text} No se encontraron datos comerciales."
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
    # Wave 6 T3 (research-wave-6 S2): relevance gate on the market_validation
    # path — the niche path already filters in report.py and executor_brief.py
    # already filters its pick; without this, unrelated marketplace titles
    # ("VFX Blueprint" in a Notion-templates market) rank unfiltered. Empty
    # terms keep every candidate (candidate_is_relevant), so runs without
    # market/segment/objective text stay backward compatible.
    _gate_terms = relevance_terms(
        state.get("market"), state.get("target_segment"), state.get("objective")
    )
    candidates = [
        candidate for candidate in candidates
        if candidate_is_relevant(candidate, _gate_terms)
    ]
    # B6b (additive): re-weight from prior review decisions; absent decisions
    # leave candidates exactly as ranked (backward compatible).
    candidates, penalized_markets = _apply_prior_decision_penalties(
        candidates, state.get("prior_decisions")
    )
    if penalized_markets:
        # Deterministic re-rank with the same key after penalties.
        candidates.sort(key=lambda item: (-item["sellability"], item["title_stem"]))
    # T3/S4 (additive, annotation-only): real post-publish validation outcomes
    # annotate matching candidates; the sellability formula and ranking are
    # untouched. Absent/empty outcomes leave candidates unchanged.
    candidates = _apply_validation_feedback(
        candidates, state.get("validation_outcomes")
    )
    saturation_result = saturation(evidence)
    # T1 / S2+S5 (additive): observed demand-signal provenance surfaced in the
    # vendabilidad rationale; real numbers already feed the demand component
    # via rank_candidates, degraded sources contribute nothing fabricated.
    demand_signal = demand_signals(evidence)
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
    vendability_rationale = (
        f"{len(candidates)} candidatos comerciales evaluados. "
        f"Saturación: {saturation_result['saturation_level']}. "
        f"{multi_validated_count}/{len(candidates)} candidatos validados en 2+ marketplaces."
    )
    if demand_signal["provenance"] == "real":
        vendability_rationale += (
            f" Señales de demanda observadas: {demand_signal['observed_count']}."
        )
    elif demand_signal["provenance"] == "degraded":
        vendability_rationale += (
            " Señales de demanda degradadas: sin valores observados; "
            "no se fabrica ningún valor."
        )
    if penalized_markets:
        vendability_rationale += (
            f" penalizado por rechazo previo: {', '.join(penalized_markets)}."
        )
    scores.append({
        "criterion": "vendabilidad",
        "score": vendabilidad_score,
        "rationale": vendability_rationale,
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
