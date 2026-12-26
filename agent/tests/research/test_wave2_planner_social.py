"""Wave 2 T4 (S3): problems-area queries route around social tokens.

Experiments 2026-12-26 (docs/evaluations/PROBLEMS_AREA_EXPERIMENTS_2026-12-26.md)
showed the social tokens (twitter/instagram/facebook) attract social/podcast
noise (14 of 19 noise drops) without adding indexability — SearXNG cannot
search inside those platforms. Routing strips the tokens and keeps the
pain-point phrasing, which is what retains evidence.
"""

from app.nodes.research.planner import build_research_plan

BASE_STATE = {
    "market": "plantillas digitales",
    "target_segment": "repostería casera",
    "objective": "Encontrar problemas que puedan resolverse con plantillas",
    "geography": "Argentina",
    "language": "es",
}

SOCIAL_TOKENS = ("twitter", "instagram", "facebook")


def _problems_queries() -> list[str]:
    result = build_research_plan(dict(BASE_STATE))
    task = next(t for t in result["research_plan"] if t["area"] == "problems")
    return task["queries"]


def test_problems_queries_contain_no_social_tokens():
    for query in _problems_queries():
        assert not any(tok in query.lower() for tok in SOCIAL_TOKENS), query


def test_routed_queries_keep_pain_point_phrasing():
    queries = _problems_queries()
    assert any("dificultades" in q for q in queries)
    assert any("dificultad vender gestionar pedidos" in q for q in queries)
    assert any("problemas comunes" in q for q in queries)


def test_problems_baseline_count_unchanged():
    # Routing, not deletion: 10 fixed queries + 2 appended variations = 12.
    assert len(_problems_queries()) == 12