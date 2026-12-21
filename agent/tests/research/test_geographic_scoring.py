"""Geographic scoring must not charge a component that was never measured.

The planner defaults geography to "Argentina" when the request leaves it empty
(`planner.py`), so the generated queries are geo-targeted. The worker reads the
raw state field (`worker.py`) and tags nothing when it is None, so no evidence
carries `geo_relevance == "target_market"`. The evaluator then charges quality
points for geographic coverage that was never measured, and reports it in the
rationale as a defect ("Cobertura geográfica: 0/2").

When the request does not specify a geography, the geographic component is
excluded from the quality score and the rationale states that it was not
measured. When a geography is specified, the original formula is unchanged.
"""

from app.nodes.research.evaluator import evaluate_opportunity

# 2 evidence items on 2 domains, confidence "high" (weight 1.0), avg = 1.0.
# coverage_score = min(10, 2*0.5 + 2*0.5) = 2.0
# No geography -> quality = 1.0*10 = 10.0 -> final = 2.0*0.4 + 10.0*0.6 = 6.8
NO_GEOGRAPHY_SCORE = 6.8
# Geography given, 0 matches -> quality = 1.0*7 + 0.0*3 = 7.0 -> final = 5.0
ZERO_COVERAGE_SCORE = 5.0
# Geography given, all match -> quality = 1.0*7 + 1.0*3 = 10.0 -> final = 6.8
FULL_COVERAGE_SCORE = 6.8


def _evidence(geo_relevance):
    return [
        {
            "area": "demand",
            "source": "ejemplo-a.com",
            "title": "Plantillas de Notion",
            "observation": "Plantillas digitales para organizacion",
            "confidence": "high",
            "geo_relevance": geo_relevance,
        },
        {
            "area": "demand",
            "source": "ejemplo-b.com",
            "title": "Modelos de negocio",
            "observation": "Modelos de negocio digitales",
            "confidence": "high",
            "geo_relevance": geo_relevance,
        },
    ]


def _evaluate(evidence, **extra):
    return evaluate_opportunity(
        {
            "evidence": evidence,
            "research_type": "niche_discovery",
            **extra,
        }
    )


def _demand_score(result):
    return next(
        score for score in result["scores"]
        if score["criterion"] == "demanda"
    )


def test_missing_geography_does_not_charge_the_unmeasured_component():
    """A request without geography must not lose the 3 quality points."""
    result = _evaluate(_evidence(None))
    score = _demand_score(result)

    assert score["score"] == NO_GEOGRAPHY_SCORE
    assert score["evidence_count"] == 2
    assert score["domains_count"] == 2


def test_missing_geography_rationale_states_it_was_not_measured():
    """The rationale must not report a coverage defect that was not measured."""
    result = _evaluate(_evidence(None))
    rationale = _demand_score(result)["rationale"]

    assert "no medida" in rationale.lower()
    assert "Cobertura geográfica: 0/2" not in rationale


def test_geography_present_keeps_the_original_formula_at_zero_coverage():
    """With a geography and no matches the old formula still applies."""
    result = _evaluate(_evidence(None), geography="Argentina")
    score = _demand_score(result)

    assert score["score"] == ZERO_COVERAGE_SCORE
    assert "Cobertura geográfica: 0/2" in score["rationale"]


def test_geography_present_with_full_coverage_is_unchanged():
    """With a geography and every item matching, the score is untouched."""
    result = _evaluate(
        _evidence("target_market"), geography="Argentina"
    )
    score = _demand_score(result)

    assert score["score"] == FULL_COVERAGE_SCORE
    assert "Cobertura geográfica: 2/2" in score["rationale"]