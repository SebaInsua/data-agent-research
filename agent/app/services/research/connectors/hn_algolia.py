"""Hacker News (Algolia API) social-listening connector (T4 / S4; wave-3 T2).

HN Algolia is free and needs no API key. It indexes Hacker News stories, a real
demand signal for developer/digital-product topics. Caveat: HN is an
English-language, tech-oriented community, so Spanish niche queries often
return zero stories; an empty result is reported as "no signal" (an empty list),
not a degraded failure.

Wave-3 T2 (S1/D7): the hit limit is raised from 5 to ``MAX_HITS`` (10) per
query, and every search carries the free Algolia recency filter
``numericFilters=created_at_i>{epoch}`` with the epoch computed at call time
(~1 year back via ``RECENCY_WINDOW_DAYS``), so results stay current. Queries
remain deterministic (target segment first, then market).
"""
import time

from app.services.research.connectors.base import EvidenceProvider, make_evidence

HN_ALGOLIA_SEARCH_URL = "https://hn.algolia.com/api/v1/search"
HN_DISCUSSION_BASE = "https://news.ycombinator.com/item?id="
MAX_QUERIES = 2
MAX_HITS = 10  # raised from 5 (wave-3 T2): moderate increase, still cheap
RECENCY_WINDOW_DAYS = 365
MAX_TITLE = 200


def _recency_cutoff(now=None) -> int:
    """Unix epoch ~``RECENCY_WINDOW_DAYS`` before ``now`` (call time by default).

    Deterministic given the clock; used as Algolia's free
    ``numericFilters=created_at_i>{cutoff}`` recency filter (wave-3 T2).
    """
    if now is None:
        now = time.time()
    return int(now) - RECENCY_WINDOW_DAYS * 24 * 60 * 60


class HnAlgoliaProvider(EvidenceProvider):
    """Hacker News story search via the Algolia API (no authentication)."""

    name = "hn_algolia"
    evidence_type = "social_signal"
    source_type = "hn"

    def __init__(self, client=None, timeout=20.0):
        self._client = client
        self._timeout = timeout

    @staticmethod
    def build_queries(market, target_segment) -> list:
        """Candidate search queries: target segment first, then market (deduped)."""
        queries = []
        seen = set()
        for term in (target_segment, market):
            if not term:
                continue
            cleaned = " ".join(str(term).split())
            if cleaned and cleaned.lower() not in seen:
                seen.add(cleaned.lower())
                queries.append(cleaned)
        return queries[:MAX_QUERIES]

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None) -> list:
        queries = self.build_queries(market, target_segment)
        if not queries:
            return []
        items = []
        for query in queries:
            items.extend(self._search(area, query))
        return items

    def _search(self, area, query) -> list:
        client = self._client
        owns_client = client is None
        if owns_client:
            import httpx
            client = httpx.Client(timeout=self._timeout,
                                  headers={"User-Agent": "ResearchAgent/1.0"})
        try:
            response = client.get(
                HN_ALGOLIA_SEARCH_URL,
                params={
                    "query": query,
                    "tags": "story",
                    "hitsPerPage": MAX_HITS,
                    # Free Algolia recency filter: only stories created within
                    # the last ~year (wave-3 T2, computed at call time).
                    "numericFilters": f"created_at_i>{_recency_cutoff()}",
                },
            )
            if response.status_code != 200:
                return []
            hits = (response.json() or {}).get("hits", []) or []
            return [self._to_evidence(area, query, hit)
                    for hit in hits if hit.get("title")]
        finally:
            if owns_client:
                client.close()

    @staticmethod
    def _to_evidence(area, query, hit) -> dict:
        title = str(hit.get("title", "")).strip()[:MAX_TITLE]
        url = str(hit.get("url", "")).strip() or \
            f"{HN_DISCUSSION_BASE}{hit.get('objectID')}"
        points = hit.get("points") or 0
        comments = hit.get("num_comments") or 0
        created = hit.get("created_at") or ""
        observation = f"Hacker News '{title}': {points} points, {comments} comments"
        if created:
            observation += f" (posted {created})"
        return make_evidence(
            area,
            source="hn_algolia:search",
            url=url,
            title=title,
            observation=observation,
            evidence_type="social_signal",
            source_type="hn",
            confidence="medium",
            data_mode=None,
            source_metadata={
                "provider": "hn_algolia",
                "query": query,
                "points": points,
                "num_comments": comments,
                "created_at": created,
                "object_id": hit.get("objectID"),
                "is_synthetic": False,
            },
        )


__all__ = ["HnAlgoliaProvider"]