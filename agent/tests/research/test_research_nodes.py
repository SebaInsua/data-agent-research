from app.nodes.research.planner import build_research_plan
from app.nodes.research.aggregator import aggregate_evidence
from app.nodes.research.evaluator import evaluate_opportunity
from app.nodes.research.report import generate_report


def test_planner_creates_three_research_areas():
    result = build_research_plan({
        "market": "productos digitales",
        "target_segment": "repostería casera",
        "objective": "Encontrar problemas que puedan resolverse con plantillas",
        "geography": "Argentina",
        "language": "es",
    })
    assert [task["area"] for task in result["research_plan"]] == [
        "demand", "competitors", "problems"
    ]
    assert all(task["queries"] for task in result["research_plan"])


def test_aggregator_deduplicates_urls_and_reports_missing_areas():
    evidence = [
        {"area": "demand", "url": "https://example.com/a", "source": "example.com"},
        {"area": "demand", "url": "https://example.com/a/", "source": "example.com"},
    ]
    result = aggregate_evidence({"evidence": evidence})
    assert len(result["evidence"]) == 1
    assert any("competitors" in item for item in result["limitations"])


def test_aggregator_deduplicates_identical_content_on_different_urls():
    evidence = [
        {"area": "demand", "url": "https://site-a.com/a", "title": "Emprendedores", "observation": "Mercado digital."},
        {"area": "demand", "url": "https://site-b.com/a", "title": "Emprendedores", "observation": "Mercado digital."},
    ]
    result = aggregate_evidence({"evidence": evidence})
    assert len(result["evidence"]) == 1


def test_evaluator_scores_evidence_coverage_not_sales():
    result = evaluate_opportunity({"evidence": [
        {"area": "demand", "source": "one.test"},
        {"area": "demand", "source": "two.test"},
    ]})
    demand = next(item for item in result["scores"] if item["criterion"] == "demanda")
    assert demand["evidence_count"] == 2
    # Verificar ausencia de datos comerciales con aserci�n sobre mensaje exacto
    rationale_lower = demand["rationale"].lower()
    assert "no se encontraron datos comerciales." in rationale_lower, \
        f"Rationale debe mencionar ausencia de datos comerciales: {demand['rationale']}"


def test_report_marks_empty_research_as_insufficient():
    result = generate_report({
        "research_id": "r-1", "market": "M", "target_segment": "S",
        "objective": "O", "evidence": [], "scores": [], "findings": [],
    })
    assert result["report"]["status"] == "insufficient_evidence"
    assert result["status"] == "insufficient_evidence"
