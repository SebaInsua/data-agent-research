"""Wave 6 T5 (research-wave-6, S1): consumption of extracted facts.

Covers: the evaluator's has_sales_data now requires an OBSERVED sales_count
(from LLM facts or the commercial metadata bucket), the executor brief's
price band absorbs facts prices as measured, the new observed_facts brief
field, and PRESERVES of the pre-wave-6 behaviors (gumroad-only band,
no-facts brief, metadata-only sales path).
"""

from app.nodes.research import evaluator
from app.services.research.executor_brief import build_executor_brief


def _commercial_item(**extra):
    item = {
        "area": "demand",
        "url": "https://gumroad.com/l/pack",
        "source": "gumroad.com",
        "title": "Pack de plantillas de Notion",
        "confidence": "high",
        "evidence_type": "commercial",
    }
    item.update(extra)
    return item


def _demand_rationale(result):
    scores = {item["criterion"]: item for item in result["scores"]}
    return scores["demanda"]["rationale"]


# --- evaluator: has_sales_data requires observed sales ------------------------


def test_facts_sales_count_counts_as_sales_data():
    result = evaluator.evaluate_opportunity({
        "evidence": [_commercial_item(facts={"sales_count": 42})],
    })
    assert "Se encontraron datos comerciales." in _demand_rationale(result)


def test_metadata_sales_count_counts_as_sales_data():
    """PRESERVE path: sales_count already in the commercial bucket."""
    result = evaluator.evaluate_opportunity({
        "evidence": [_commercial_item(source_metadata={
            "commercial": {"marketplace": "Gumroad", "sales_count": 7},
        })],
    })
    assert "Se encontraron datos comerciales." in _demand_rationale(result)


def test_commercial_without_observed_sales_loses_the_claim():
    """Wave 6 T5: commercial evidence alone no longer claims sales data."""
    result = evaluator.evaluate_opportunity({
        "evidence": [_commercial_item(source_metadata={
            "commercial": {"marketplace": "Gumroad"},
        })],
    })
    assert "No se encontraron datos comerciales." in _demand_rationale(result)


def test_facts_sales_count_bool_and_negative_rejected():
    result = evaluator.evaluate_opportunity({
        "evidence": [_commercial_item(facts={"sales_count": True})],
    })
    assert "No se encontraron datos comerciales." in _demand_rationale(result)

    result = evaluator.evaluate_opportunity({
        "evidence": [_commercial_item(facts={"sales_count": -3})],
    })
    assert "No se encontraron datos comerciales." in _demand_rationale(result)


# --- executor brief: facts join the measured price pool ------------------------


def _report_with(evidence):
    return {
        "market": "plantillas notion",
        "target_segment": "creadores",
        "objective": "Validar demanda.",
        "evidence": evidence,
        "candidates": [],
    }


def test_facts_price_extends_band_as_measured():
    evidence = [
        _commercial_item(facts={"price": 12, "currency": "USD"}),
        _commercial_item(url="https://gumroad.com/l/otro",
                         facts={"price": 20, "currency": "USD"}),
    ]
    brief = build_executor_brief(_report_with(evidence))
    band = brief["price_band"]
    assert band["provenance"] == "real"
    assert band["min"] == 12
    assert band["max"] == 20
    assert band["sample_count"] == 2


def test_gumroad_only_band_preserved():
    """PRESERVE: gumroad connector prices keep driving the measured band."""
    evidence = [{
        "source_type": "gumroad",
        "url": "https://gumroad.com/l/g",
        "source_metadata": {"product": {"price": 9, "currency": "USD"}},
    }]
    brief = build_executor_brief(_report_with(evidence))
    assert brief["price_band"]["provenance"] == "real"
    assert brief["price_band"]["sample_count"] == 1


# --- executor brief: observed_facts field --------------------------------------


def test_observed_facts_aggregates_numeric_fields():
    evidence = [
        _commercial_item(facts={
            "rating": 4.5, "reviews_count": 12, "sales_count": 30,
        }),
        _commercial_item(url="https://gumroad.com/l/b", facts={
            "rating": 4.8, "sales_count": 55,
        }),
    ]
    brief = build_executor_brief(_report_with(evidence))
    observed = brief["observed_facts"]
    assert observed["rating_average"] == 4.8  # max observed
    assert observed["reviews_count"] == 12
    assert observed["sales_count"] == 55
    assert observed["provenance"] == "extracted"
    assert brief["provenance"]["measured"]["observed_facts"] == "extracted"


def test_observed_facts_unavailable_without_facts():
    """PRESERVE: a facts-free brief keeps every prior field and reports the
    new one as unavailable."""
    brief = build_executor_brief(_report_with([_commercial_item()]))
    observed = brief["observed_facts"]
    assert observed == {
        "rating_average": None, "reviews_count": None,
        "sales_count": None, "provenance": "unavailable",
    }
    assert brief["provenance"]["measured"]["observed_facts"] == "unavailable"