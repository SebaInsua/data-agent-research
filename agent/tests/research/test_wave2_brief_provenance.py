"""Wave 2 T2 (S2) — executor brief demand_signals provenance honesty.

S2 (odd/tasks/research-wave-2.md): the brief marked `demand_signals`
provenance "real" for any non-empty list, although snippet-based
`demand_signal` observations carry no measured numbers — contradicting the
honesty rule candidate_scoring already applies. Rule under test:

- snippet-based `demand_signal` observations (no numbers) -> "derived";
- signals that genuinely carry measured numbers (Gumroad rating_average /
  rating_count) -> "real" (unchanged);
- empty list -> "unavailable" (unchanged);
- mixed lists follow the candidate_scoring.demand_signals() convention:
  observed measured numbers make the field "real".
"""
from app.services.research.executor_brief import (
    build_executor_brief,
    render_brief_markdown,
)


def _snippet_item(observation="muchos preguntan cómo costear tortas"):
    return {
        "area": "demand",
        "source": "search",
        "url": "https://reddit.com/r/reposteria",
        "title": "foro reposteria",
        "observation": observation,
        "source_type": "demand_signal",
    }


def _gumroad_rating_item(average=4.8, count=120, name="TallerCostos"):
    return {
        "area": "demand",
        "source": "gumroad:discover",
        "url": f"https://example.gumroad.com/l/{name}",
        "title": name,
        "observation": f"Gumroad: {name}",
        "source_type": "gumroad",
        "source_metadata": {
            "provider": "gumroad",
            "product": {
                "name": name,
                "price": 39.0,
                "currency": "usd",
                "rating_average": average,
                "rating_count": count,
            },
        },
    }


def _report(evidence):
    return {
        "candidates": [],
        "evidence": evidence,
        "target_segment": "reposteria",
        "objective": "producto digital de reposteria",
    }


def test_snippet_based_demand_signals_are_derived_not_real():
    brief = build_executor_brief(_report([_snippet_item()]))
    # The snippet observation is still collected...
    assert brief["demand_signals"] == ["muchos preguntan cómo costear tortas"]
    # ...but a list without measured numbers is not "real" (S2).
    provenance = brief["provenance"]["measured"]["demand_signals"]
    assert provenance == "derived"


def test_measured_numeric_demand_signals_keep_real():
    brief = build_executor_brief(_report([_gumroad_rating_item()]))
    assert any("rating 4.8/5" in signal for signal in brief["demand_signals"])
    provenance = brief["provenance"]["measured"]["demand_signals"]
    assert provenance == "real"


def test_empty_demand_signals_stay_unavailable():
    brief = build_executor_brief(_report([]))
    assert brief["demand_signals"] == []
    provenance = brief["provenance"]["measured"]["demand_signals"]
    assert provenance == "unavailable"


def test_mixed_signals_are_real_when_measured_numbers_exist():
    # candidate_scoring.demand_signals() convention: observed measured numbers
    # drive "real"; the snippet observation is still collected alongside.
    brief = build_executor_brief(
        _report([_snippet_item(), _gumroad_rating_item()])
    )
    assert len(brief["demand_signals"]) == 2
    assert brief["provenance"]["measured"]["demand_signals"] == "real"


def test_markdown_labels_demand_signal_provenance():
    md = render_brief_markdown(
        build_executor_brief(_report([_snippet_item()]))
    )
    assert "Señales de demanda (derived)" in md
    md_real = render_brief_markdown(
        build_executor_brief(_report([_gumroad_rating_item()]))
    )
    assert "Señales de demanda (real)" in md_real