"""Wave-3 D tests (T1-T4 / S1, weakness D7): connector source-quality fixes.

- T1: Google Trends receives the research geography and sends a deterministic
  ISO-3166 alpha-2 ``geo`` code; unknown geography keeps the worldwide
  fallback (``geo=""``) — never fabricated.
- T2: HN Algolia raises the hit limit and adds the free Algolia recency
  filter ``numericFilters=created_at_i>{epoch ~1 year ago}`` computed at call
  time; queries stay deterministic.
- T3: Reddit is ON by default whenever credentials are present (env opt-in);
  without credentials it is skipped with an explicit warning line.
- T4: Wikipedia derives more deterministic candidate titles from the market /
  segment terms and tolerates 404s (skip missing titles, never crash).

All HTTP/pytrends seams are mocked; no network access.
"""
import sys
import time
import types

import httpx
import pytest

from app.services.research.connectors import trends as trends_module
from app.services.research.connectors import wikipedia as wiki_module
from app.services.research.connectors.hn_algolia import HnAlgoliaProvider
from app.services.research.connectors.wikipedia import (
    MAX_CANDIDATES,
    _candidate_titles,
)


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


# ---------------------------------------------------------------------------
# T1 — Trends geo ISO-3166
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("geography, expected", [
    ("Argentina", "AR"),
    ("argentina", "AR"),
    ("ARGENTINA", "AR"),
    ("España", "ES"),
    ("Spain", "ES"),
    ("México", "MX"),
    ("Mexico", "MX"),
    ("Colombia", "CO"),
    ("Chile", "CL"),
    ("Perú", "PE"),
    ("Peru", "PE"),
    ("Uruguay", "UY"),
    ("Brasil", "BR"),
    ("Brazil", "BR"),
    ("USA", "US"),
    ("US", "US"),
    ("Estados Unidos", "US"),
    ("United States", "US"),
    ("Venezuela", "VE"),
    ("Ecuador", "EC"),
    # Unknown geography -> worldwide fallback, never fabricated.
    ("Atlántida", ""),
    ("Narnia", ""),
    (None, ""),
    ("", ""),
    ("   ", ""),
])
def test_t1_geo_map_resolves_iso2_or_worldwide_fallback(geography, expected):
    assert trends_module.resolve_geo_code(geography) == expected


def test_t1_geo_map_passes_through_known_iso2_codes():
    # A caller that already supplies the alpha-2 code gets it unchanged.
    assert trends_module.resolve_geo_code("AR") == "AR"
    assert trends_module.resolve_geo_code("es") == "ES"
    # An unknown 2-letter string is NOT treated as a code.
    assert trends_module.resolve_geo_code("XY") == ""


def test_t1_trends_fetch_passes_mapped_geo_to_pytrends(monkeypatch):
    """The resolved ISO-3166 code reaches build_payload; unknown -> ''."""
    recorded = {}

    class FakeTrendReq:
        def __init__(self, *args, **kwargs):
            pass

        def build_payload(self, keywords, timeframe=None, geo=None):
            recorded["geo"] = geo

        def interest_over_time(self):
            return None

        def related_queries(self):
            return {}

    fake_pkg = types.ModuleType("pytrends")
    fake_request = types.ModuleType("pytrends.request")
    fake_request.TrendReq = FakeTrendReq
    fake_pkg.request = fake_request
    monkeypatch.setitem(sys.modules, "pytrends", fake_pkg)
    monkeypatch.setitem(sys.modules, "pytrends.request", fake_request)

    provider = trends_module.TrendsProvider()
    provider._fetch(["cursos"], "Argentina")
    assert recorded["geo"] == "AR"
    provider._fetch(["cursos"], "Atlántida")
    assert recorded["geo"] == ""  # worldwide fallback, not fabricated


def test_t1_trends_evidence_records_geo_provenance(monkeypatch):
    fake_data = {
        "geo": "AR",
        "interest": {"cursos": [{"period": "2026-12-01", "value": 100.0}]},
        "related": {},
    }
    monkeypatch.setattr(
        trends_module.TrendsProvider, "_fetch",
        lambda self, keywords, geography: fake_data,
    )
    result = trends_module.TrendsProvider().collect(
        "demand", market="educacion", target_segment="cursos", geography="Argentina",
    )
    assert len(result) == 1
    assert result[0]["source_metadata"]["geo_code"] == "AR"


# ---------------------------------------------------------------------------
# T2 — HN limits + recency
# ---------------------------------------------------------------------------

def test_t2_hn_request_uses_recency_filter_and_raised_limit():
    captured = {}

    def handler(request):
        captured["params"] = request.url.params
        return httpx.Response(200, json={"hits": []})

    provider = HnAlgoliaProvider(client=_client(handler))
    provider.collect("demand", market="Gastronomia", target_segment="cocineros")

    params = captured["params"]
    assert params["hitsPerPage"] == "10"  # raised from the old 5-hit cap
    numeric = params["numericFilters"]
    assert numeric.startswith("created_at_i>")
    cutoff = int(numeric.split(">", 1)[1])
    now = int(time.time())
    one_year = 365 * 24 * 60 * 60
    # cutoff is ~1 year before call time (small tolerance for run duration)
    assert now - one_year - 3600 <= cutoff <= now - one_year + 3600


def test_t2_hn_recency_cutoff_is_deterministic_window():
    from app.services.research.connectors import hn_algolia as hn_module
    now = 1_800_000_000
    cutoff = hn_module._recency_cutoff(now=now)
    assert cutoff == now - hn_module.RECENCY_WINDOW_DAYS * 24 * 60 * 60


def test_t2_hn_queries_stay_deterministic():
    queries = HnAlgoliaProvider.build_queries("Gastronomia", "cocineros caseros")
    assert queries == ["cocineros caseros", "Gastronomia"]


# ---------------------------------------------------------------------------
# T3 — Reddit on by default with credentials
# ---------------------------------------------------------------------------

def test_t3_reddit_on_by_default_when_credentials_present(monkeypatch):
    from app.services.research.connectors import reddit as reddit_module
    monkeypatch.setenv("REDDIT_CLIENT_ID", "cid")
    monkeypatch.setenv("REDDIT_CLIENT_SECRET", "csec")
    monkeypatch.delenv("REDDIT_ENABLED", raising=False)
    provider = reddit_module.get_reddit_provider()
    assert provider.enabled is True
    assert provider.credentials_present


def test_t3_reddit_skips_with_explicit_warning_without_credentials(monkeypatch, caplog):
    from app.services.research.connectors import reddit as reddit_module

    def no_http(request):
        raise AssertionError("HTTP must not be called without credentials")

    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("REDDIT_ENABLED", raising=False)
    provider = reddit_module.get_reddit_provider(client=_client(no_http))
    with caplog.at_level("WARNING"):
        items = provider.collect("demand", market="Gastronomia")
    assert items == []  # skipped, not a degraded failure
    messages = " ".join(r.getMessage() for r in caplog.records)
    assert "REDDIT_CLIENT_ID" in messages
    assert "REDDIT_CLIENT_SECRET" in messages


def test_t3_reddit_explicit_disable_overrides_credentials(monkeypatch):
    from app.services.research.connectors import reddit as reddit_module
    monkeypatch.setenv("REDDIT_CLIENT_ID", "cid")
    monkeypatch.setenv("REDDIT_CLIENT_SECRET", "csec")
    monkeypatch.setenv("REDDIT_ENABLED", "0")
    provider = reddit_module.get_reddit_provider()
    assert provider.enabled is False


def test_t3_reddit_provider_default_enabled_follows_credentials():
    from app.services.research.connectors.reddit import RedditProvider
    with_creds = RedditProvider(client_id="cid", client_secret="csec")
    assert with_creds.enabled is True
    without_creds = RedditProvider()
    assert without_creds.enabled is False


# ---------------------------------------------------------------------------
# T4 — Wikipedia titles + 404 tolerance
# ---------------------------------------------------------------------------

def test_t4_wikipedia_derives_more_titles_up_to_cap():
    titles = _candidate_titles(
        "plantillas de notion",
        "freelancers y creadores de contenido",
    )
    # Expanded beyond the old 2-title cap; market terms still come first.
    assert len(titles) == MAX_CANDIDATES
    assert MAX_CANDIDATES > 2
    assert titles[:2] == ["Plantillas", "Notion"]
    assert "Freelancers" in titles


def test_t4_wikipedia_adds_multiword_phrase_candidates():
    titles = _candidate_titles("plantillas de notion", None)
    assert "Plantillas" in titles
    assert "Notion" in titles
    # Deterministic phrase phrasing (stopwords removed, title-cased).
    assert "Plantillas Notion" in titles


def test_t4_wikipedia_single_word_market_unchanged():
    titles = _candidate_titles("productividad", "notion")
    assert titles == ["Productividad", "Notion"]


def test_t4_wikipedia_skips_404_titles_and_keeps_successes(monkeypatch):
    payload = {"items": [{"timestamp": "2026110100", "views": 300}]}
    fetched = []

    def fake_get(url, headers=None, timeout=8):
        fetched.append(url)

        class R:
            status_code = 404 if "Productividad" in url else 200

            def json(self):
                return payload

        return R()

    monkeypatch.setattr(wiki_module, "_http_get", fake_get)
    result = wiki_module.WikipediaPageviewsProvider().collect(
        "demand", market="productividad", target_segment="notion", language="es",
    )
    # The 404 title is skipped silently; the connector does not crash.
    assert len(result) == 1
    assert result[0]["data_mode"] is None
    assert result[0]["url"].endswith("/wiki/Notion")


def test_t4_wikipedia_mixed_404_and_errors_do_not_crash(monkeypatch):
    payload = {"items": [{"timestamp": "2026110100", "views": 100}]}

    class R404:
        status_code = 404

    class R500:
        status_code = 500

    class R200:
        status_code = 200

        def json(self):
            return payload

    def fake_get(url, headers=None, timeout=8):
        if "Notion" in url:
            return R200()
        if "Productividad" in url:
            return R500()
        return R404()

    monkeypatch.setattr(wiki_module, "_http_get", fake_get)
    result = wiki_module.WikipediaPageviewsProvider().collect(
        "demand", market="productividad", target_segment="notion",
    )
    assert len(result) == 1
    assert result[0]["data_mode"] is None