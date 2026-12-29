
from datetime import datetime
from typing import Annotated, Any, TypedDict
import operator

from app.services.research.url_dedup import normalized_url_key


class ReplacedEvidence(list):
    """Replace marker for the ``evidence`` state key (S1, research-followups F1).

    ``aggregate_evidence`` wraps its deduped + area-capped + domain-capped list
    in this marker so ``merge_evidence`` REPLACES the worker's accumulated
    evidence instead of merging the capped subset back into the full uncapped
    list. The worker's incremental per-task appends return plain lists and
    keep the merge/dedupe semantics untouched. The marker never persists in
    state: ``merge_evidence`` normalizes it to a plain ``list`` when the
    reducer runs. Because it subclasses ``list``, direct callers of
    ``aggregate_evidence`` (e.g. the differential harness) keep seeing an
    ordinary evidence list.
    """


def merge_evidence(existing, incoming):
    if isinstance(incoming, ReplacedEvidence):
        # S1 (research-followups F1): the aggregate node replaces the
        # accumulated worker evidence with the capped list; never merge it
        # back into the uncapped items already in state.
        return list(incoming)

    unique = {}

    for item in (existing or []) + (incoming or []):
        # S4 (research-wave-1 T2): the shared normalized key drops scheme/www,
        # trailing slashes, the query string AND the fragment, so query-param
        # variants of the same URL no longer survive as duplicate evidence.
        key = normalized_url_key(item.get("url", ""))

        if not key:
            key = repr(sorted(item.items()))

        unique.setdefault(key, item)

    return list(unique.values())


def merge_counts(existing, incoming):
    merged = dict(existing or {})

    for key, value in (incoming or {}).items():
        merged[key] = merged.get(key, 0) + value

    return merged


class ResearchState(TypedDict, total=False):
    research_id: str
    thread_id: str
    market: str
    target_segment: str
    objective: str
    geography: str | None
    language: str
    max_results_per_query: int
    use_data_connectors: bool
    research_type: str
    niche_catalog: list[dict[str, Any]]
    prior_research: dict[str, Any] | None
    prior_decisions: list[dict[str, Any]] | None
    validation_outcomes: list[dict[str, Any]] | None
    research_plan: list[dict[str, Any]]
    current_task: dict[str, Any]
    evidence: Annotated[list[dict[str, Any]], merge_evidence]
    errors: Annotated[list[str], operator.add]
    discarded: Annotated[dict[str, int], merge_counts]
    scores: list[dict[str, Any]]
    findings: list[str]
    candidates: list[dict[str, Any]]
    limitations: list[str]
    report: dict[str, Any]
    status: str
    started_at: datetime
