"""Tests for social-listening connectors (T4 / S4): HN Algolia + Reddit.

HN Algolia is free and needs no key (English/tech community). Reddit is opt-in
via OAuth app credentials and degrades to "disabled" (empty, not degraded) when
credentials are absent. Both feed additive evidence; neither raises into the run.
"""
import sys

sys.path.insert(0, '.')

import httpx

from app.services.research.connectors.hn_algolia import HnAlgoliaProvider
from app.services.research.connectors.reddit import RedditProvider


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


# --- HN Algolia ---

def test_hn_build_queries_dedup_and_cap():
    queries = HnAlgoliaProvider.build_queries("Gastronomia", "cocineros caseros")
    assert queries == ["cocineros caseros", "Gastronomia"]
    # market equals segment -> deduped
    assert HnAlgoliaProvider.build_queries("x", "x") == ["x"]


def test_hn_parses_hits_into_evidence():
    def handler(request):
        return httpx.Response(200, json={"nbHits": 2, "hits": [
            {"title": "Digital products for cooks", "url": "https://example.com/a",
             "points": 42, "num_comments": 7, "created_at": "2026-12-01T00:00:00Z",
             "objectID": "1"},
            {"title": "Cooking templates", "url": "",  # no url -> HN discussion link
             "points": 5, "num_comments": 0, "created_at": "2026-12-02T00:00:00Z",
             "objectID": "2"},
        ]})

    provider = HnAlgoliaProvider(client=_client(handler))
    items = provider.collect("demand", market="Gastronomia", target_segment="cocineros caseros")
    # two queries -> two searches, but mock returns same hits; dedupe by url not applied here
    assert len(items) >= 1
    first = items[0]
    assert first["source_type"] == "hn"
    meta = first["source_metadata"]
    assert meta["points"] == 42
    assert meta["num_comments"] == 7


def test_hn_zero_hits_returns_empty():
    def handler(request):
        return httpx.Response(200, json={"nbHits": 0, "hits": []})

    provider = HnAlgoliaProvider(client=_client(handler))
    items = provider.collect("demand", market="Gastronomia", target_segment="cocineros caseros")
    assert items == []  # legitimate "no signal", not a degraded failure


def test_hn_non_200_returns_empty():
    def handler(request):
        return httpx.Response(500, json={})

    provider = HnAlgoliaProvider(client=_client(handler))
    items = provider.collect("demand", market="Gastronomia", target_segment="cocineros")
    assert items == []


# --- Reddit ---

def test_reddit_disabled_without_creds_returns_empty():
    def handler(request):
        raise AssertionError("HTTP must not be called when Reddit is disabled")

    provider = RedditProvider(client=_client(handler))  # no creds, not enabled
    assert provider.collect("demand", market="Gastronomia") == []


def test_reddit_oauth_then_search():
    def handler(request):
        if request.url.path == "/api/v1/access_token":
            return httpx.Response(200, json={"access_token": "tok123"})
        # search endpoint
        assert request.headers["Authorization"] == "Bearer tok123"
        return httpx.Response(200, json={"data": {"children": [
            {"data": {"title": "Selling recipe templates", "url": "https://reddit.com/r/x",
                      "score": 120, "num_comments": 30, "created_utc": 1790000000,
                      "subreddit": "sidehustle"}},
        ]}})

    provider = RedditProvider(
        client_id="cid", client_secret="csec", enabled=True, client=_client(handler),
    )
    # single query (market only) -> single search -> single result
    items = provider.collect("demand", market="Gastronomia")
    assert len(items) == 1
    item = items[0]
    assert item["source_type"] == "reddit"
    meta = item["source_metadata"]
    assert meta["score"] == 120
    assert meta["num_comments"] == 30


def test_reddit_token_failure_degrades():
    def handler(request):
        return httpx.Response(401, json={"error": "invalid_client"})

    provider = RedditProvider(
        client_id="cid", client_secret="csec", enabled=True, client=_client(handler),
    )
    items = provider.collect("demand", market="Gastronomia")
    # base.collect converts the raised error into one degraded note
    assert len(items) == 1
    assert items[0]["data_mode"] == "degraded"


# --- wiring ---

def test_connector_providers_include_social_listening():
    from app.nodes.research.worker import _connector_providers
    names = [p.name for p in _connector_providers()]
    assert "hn_algolia" in names
    assert "reddit" in names