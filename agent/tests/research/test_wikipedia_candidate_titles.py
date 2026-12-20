"""Tests for Wikipedia pageviews candidate-title extraction (S5 demand signal).

The pageviews provider derives article titles from the market / target segment.
Whole phrases rarely exist as Wikipedia articles, so the extraction keeps the
significant words (stopwords removed) and puts market terms first. These tests
pin that behavior without any network access.
"""
from app.services.research.connectors.wikipedia import (
    MAX_CANDIDATES,
    STOPWORDS,
    _candidate_titles,
)


def test_extracts_significant_words_not_full_phrase():
    titles = _candidate_titles("plantillas de Notion", None)
    # The meaningful keyword survives; the stopword "de" is dropped.
    assert "Notion" in titles
    assert "Plantillas" in titles
    assert "De" not in titles
    assert "Plantillas de Notion" not in titles


def test_market_terms_come_first_and_cap_applies():
    titles = _candidate_titles(
        "plantillas de Notion",
        "freelancers y creadores de contenido",
    )
    assert len(titles) <= MAX_CANDIDATES
    # Market keyword is in the limited slot set.
    assert "Notion" in titles


def test_stopwords_never_become_candidates():
    titles = _candidate_titles("curso de ingles para emprendedores", None)
    for title in titles:
        assert title.lower() not in STOPWORDS
    assert "Curso" in titles or "Emprendedores" in titles


def test_deduplicates_case_insensitively():
    titles = _candidate_titles("notion", "Notion")
    assert titles.count("Notion") == 1


def test_empty_inputs_return_no_candidates():
    assert _candidate_titles(None, None) == []
    assert _candidate_titles("", "  ") == []
