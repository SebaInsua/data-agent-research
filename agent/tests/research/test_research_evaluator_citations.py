"""T3 / S3 — Anti-hallucination citation rule for the evaluator.

Every evidence-backed finding must cite the evidence URLs supporting it;
the evaluator rejects uncited claims with a limitation. Absence findings
(count == 0) are exempt: they describe the empty evidence base.
"""

from app.nodes.research import evaluator


# Fixed fixture used by the score-preservation test. Scores must match the
# pre-change evaluator exactly (change is additive: citations only).
FIXED_EVIDENCE = [
    {
        "area": "demand",
        "url": "https://blog.example/demand-1",
        "source": "blog.example",
        "confidence": "high",
        "geo_relevance": "target_market",
        "evidence_type": "commercial",
        # Wave 6 T5 re-point: the fixture pins "Se encontraron datos
        # comerciales"; has_sales_data now requires an OBSERVED sales_count
        # (facts or commercial bucket). facts.sales_count keeps the pinned
        # rationale without touching the scores (scoring reads no facts).
        "facts": {"sales_count": 42},
    },
    {
        "area": "demand",
        "url": "https://forum.example/demand-2",
        "source": "forum.example",
        "confidence": "high",
        "geo_relevance": "target_market",
        "evidence_type": "listing",
    },
    {
        "area": "demand",
        "url": "https://news.example/demand-3",
        "source": "news.example",
        "confidence": "medium",
        "geo_relevance": "other",
        "evidence_type": "listing",
    },
    {
        "area": "competitors",
        "url": "https://shop.example/comp-1",
        "source": "shop.example",
        "confidence": "medium",
        "geo_relevance": "other",
        "evidence_type": "listing",
    },
]


def test_evidence_urls_returns_sorted_unique_urls():
    items = [
        {"url": "https://b.example/2"},
        {"url": "https://a.example/1"},
        {"url": "https://b.example/2"},
        {"source": "no-url-item"},
    ]
    assert evaluator._evidence_urls(items) == [
        "https://a.example/1",
        "https://b.example/2",
    ]


def test_supported_findings_cite_real_evidence_urls():
    result = evaluator.evaluate_opportunity({"evidence": FIXED_EVIDENCE})
    # AREAS order: demanda (count>0, score>=4), competencia (count>0, score<4).
    demand_finding = result["findings"][0]
    assert "[Fuentes:" in demand_finding
    assert "https://blog.example/demand-1" in demand_finding
    assert "https://forum.example/demand-2" in demand_finding
    assert "https://news.example/demand-3" in demand_finding
    # Citation lists at most 3 URLs.
    assert demand_finding.count("https://") <= 3

    competitors_finding = result["findings"][1]
    assert "[Fuentes: https://shop.example/comp-1]" in competitors_finding


def test_citation_lists_at_most_three_urls():
    evidence = [
        {
            "area": "problems",
            "url": f"https://s{i}.example/page",
            "source": f"s{i}.example",
            "confidence": "high",
            "geo_relevance": "target_market",
        }
        for i in range(5)
    ]
    result = evaluator.evaluate_opportunity({"evidence": evidence})
    problems_finding = result["findings"][2]
    assert problems_finding.count("https://") == 3


def test_uncited_evidence_backed_finding_is_dropped_with_limitation():
    # Safety pass exercised directly: a claim whose backing evidence does not
    # appear in the text must be dropped.
    kept, discarded = evaluator._apply_citation_safety_pass([
        (
            "El área demanda cuenta con 1 evidencias de 1 dominios "
            "diferentes. [Fuentes: https://real.example/a]",
            ["https://real.example/a"],
        ),
        (
            "Afirmación inventada sin ninguna URL de respaldo.",
            ["https://real.example/a"],
        ),
    ])
    assert kept == [
        "El área demanda cuenta con 1 evidencias de 1 dominios "
        "diferentes. [Fuentes: https://real.example/a]",
    ]
    assert discarded == 1


def test_state_fixture_producing_uncited_claim_records_limitation():
    # Evidence items without a url cannot support a citation: the generated
    # evidence-backed finding is uncited and must be dropped, with the
    # limitation recorded. Absence findings remain untouched.
    result = evaluator.evaluate_opportunity({"evidence": [
        {
            "area": "demand",
            "source": "x.example",
            "confidence": "high",
            "geo_relevance": "target_market",
        },
    ]})
    assert evaluator.CITATION_LIMITATION in result["limitations"]
    assert not any("[Fuentes:" in f for f in result["findings"])
    assert result["findings"] == [
        "No se encontraron evidencias para competencia.",
        "No se encontraron evidencias para problemas.",
    ]


def test_no_citation_limitation_when_every_claim_is_cited():
    result = evaluator.evaluate_opportunity({"evidence": FIXED_EVIDENCE})
    assert evaluator.CITATION_LIMITATION not in result["limitations"]


def test_absence_finding_is_preserved_without_citation():
    result = evaluator.evaluate_opportunity({"evidence": [
        {
            "area": "demand",
            "url": "https://blog.example/demand-1",
            "source": "blog.example",
            "confidence": "high",
            "geo_relevance": "target_market",
        },
    ]})
    problems_finding = result["findings"][2]
    assert problems_finding == "No se encontraron evidencias para problemas."
    assert "[Fuentes:" not in problems_finding
    assert evaluator.CITATION_LIMITATION not in result["limitations"]

    empty_result = evaluator.evaluate_opportunity({"evidence": []})
    assert empty_result["findings"] == [
        "No se encontraron evidencias para demanda.",
        "No se encontraron evidencias para competencia.",
        "No se encontraron evidencias para problemas.",
    ]
    assert evaluator.CITATION_LIMITATION not in empty_result["limitations"]


def test_scores_and_rationale_unchanged_for_fixed_fixture():
    # This test pins the citation work's scoring baseline. The fixture already
    # carries geo_relevance, so it must be evaluated with an explicit
    # geography: without one the geographic component is not measured and the
    # quality band renormalizes (see test_geographic_scoring.py).
    result = evaluator.evaluate_opportunity({
        "evidence": FIXED_EVIDENCE,
        "geography": "Argentina",
    })
    scores = {item["criterion"]: item for item in result["scores"]}

    assert scores["demanda"]["score"] == 6.0
    assert scores["demanda"]["evidence_count"] == 3
    assert scores["demanda"]["domains_count"] == 3
    assert "Se encontraron datos comerciales." in scores["demanda"]["rationale"]

    assert scores["competencia"]["score"] == 2.9
    assert scores["competencia"]["evidence_count"] == 1
    assert scores["competencia"]["domains_count"] == 1
    assert "No se encontraron datos comerciales." in \
        scores["competencia"]["rationale"]

    assert scores["problemas"]["score"] == 0.0
    assert scores["problemas"]["evidence_count"] == 0
    assert scores["problemas"]["rationale"] == \
        "No se encontraron evidencias para problemas."

    # Ordering preserved: the fixed quality/cobertura disclaimer stays last.
    assert result["limitations"][-1].startswith("Los puntajes miden")