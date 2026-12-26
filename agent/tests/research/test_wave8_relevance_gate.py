"""Wave-8 T3: relevance gate inflection (research-wave-8 S1).

Live run wave8-r1 (2026-12-26): 13 hotmart category candidates with intact
commercial buckets were all filtered by ``candidate_is_relevant`` because the
gate matched whole words only — the market term «electricistas» never matched
the candidate stem «mecanica electricidad electronica...». The hotmart
category connector already carries the 6-char stem rule (T2); the gate needs
the same inflection tolerance.
"""
from app.nodes.research.candidate_scoring import (
    candidate_is_relevant,
    relevance_terms,
)


def _candidate(stem):
    return {"title_stem": stem}


def test_inflected_term_matches_candidate_stem():
    terms = relevance_terms("electricistas y plomeros independientes")
    assert "electricistas" in terms
    candidate = _candidate("mecanica electricidad electronica y programacion")
    assert candidate_is_relevant(candidate, terms) is True


def test_inflected_term_matches_plomeros_to_plomeria():
    terms = {"plomeros"}
    assert candidate_is_relevant(_candidate("curso de plomeria residencial"),
                                 terms) is True


def test_whole_word_match_still_passes():
    terms = {"electricista"}
    assert candidate_is_relevant(
        _candidate("curso para electricista profesional"), terms) is True


def test_unrelated_candidate_still_filtered():
    terms = relevance_terms("electricistas y plomeros independientes")
    candidate = _candidate("cejas y pestanas pelo a pelo")
    assert candidate_is_relevant(candidate, terms) is False


def test_empty_terms_keep_every_candidate():
    assert candidate_is_relevant(_candidate("cualquier cosa"), set()) is True
    assert candidate_is_relevant(_candidate(""), set()) is True


def test_short_term_does_not_prefix_match():
    # «ia» (2 chars after stopwords) must not match unrelated words starting
    # with «ia» — the stem rule only applies to terms longer than 6 chars.
    terms = {"ia", "marketing"}
    assert candidate_is_relevant(_candidate("ia generativa"), terms) is True
    assert candidate_is_relevant(_candidate("pasteleria canina"),
                                 {"ia"}) is False