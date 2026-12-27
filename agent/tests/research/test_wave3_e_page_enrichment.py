"""Wave 3 T5 (S2/D8): full-text enrichment extended to top-N non-marketplace evidence.

The marketplace qualification pass is unchanged (MAX_URLS=8). A second,
deterministic pass ranks non-marketplace evidence by (-search_score, url key)
and fetches at most MAX_NON_MARKETPLACE_URLS, keeping the numeric-field
emission gate and the same provenance shape. All HTTP is mocked via the
module-level _http_get seam.
"""
from app.services.research.connectors import page_enrichment as pe_module


class FakeResponse:
    """Minimal requests.Response stand-in for the mocked HTTP seam."""

    def __init__(self, status_code=200, text=""):
        self.status_code = status_code
        self.text = text


COMMERCIAL_HTML = "<html><body><p>US$ 10 only. 5 sales. 2 reviews.</p></body></html>"
PLAIN_HTML = "<html><body><p>A plain page without prices.</p></body></html>"


def _evidence(url, score):
    return {
        "url": url,
        "title": f"post {url}",
        "observation": "observacion de prueba",
        "search_score": score,
    }


def test_non_marketplace_top_n_fetched_ranked_by_score(monkeypatch):
    calls = []

    def fake_get(url, headers=None, timeout=6):
        calls.append(url)
        return FakeResponse(status_code=200, text=COMMERCIAL_HTML)

    monkeypatch.setattr(pe_module, "_http_get", fake_get)
    evidence = [
        _evidence(f"https://blog{i}.test/post", float(i) / 10)
        for i in range(8)
    ]
    provider = pe_module.PageEnrichmentProvider()
    result = provider.collect("demand", evidence=evidence)

    # Bounded: only the documented top-N non-marketplace URLs are fetched.
    assert pe_module.MAX_NON_MARKETPLACE_URLS == 5
    assert len(calls) == 5
    # Ranked deterministically by score desc: scores 0.3..0.7 are the top five.
    assert set(calls) == {f"https://blog{i}.test/post" for i in range(3, 8)}
    assert len(result) == 5
    for ev in result:
        assert ev["evidence_type"] == "enriched_page"
        enrichment = ev["source_metadata"]["enrichment"]
        assert enrichment["price"] == 10.0
        assert enrichment["sales_count"] == 5
        provenance = ev["source_metadata"]["provenance"]
        assert provenance["method"] == "full_page_fetch"
        assert provenance["fetched_url"] == ev["url"]


def test_non_marketplace_pass_dedups_same_url_variant(monkeypatch):
    calls = []

    def fake_get(url, headers=None, timeout=6):
        calls.append(url)
        return FakeResponse(status_code=200, text=COMMERCIAL_HTML)

    monkeypatch.setattr(pe_module, "_http_get", fake_get)
    # Same normalized key (query stripped): fetched once, first item wins.
    evidence = [
        _evidence("https://blog.test/post?utm=1", 0.5),
        _evidence("https://blog.test/post", 0.5),
    ]
    provider = pe_module.PageEnrichmentProvider()
    result = provider.collect("demand", evidence=evidence)
    assert calls == ["https://blog.test/post?utm=1"]
    assert len(result) == 1


def test_non_marketplace_without_numeric_fields_emits_nothing(monkeypatch):
    calls = []

    def fake_get(url, headers=None, timeout=6):
        calls.append(url)
        return FakeResponse(status_code=200, text=PLAIN_HTML)

    monkeypatch.setattr(pe_module, "_http_get", fake_get)
    provider = pe_module.PageEnrichmentProvider()
    result = provider.collect("demand", evidence=[_evidence("https://blog.test/post", 0.5)])
    assert result == []
    assert len(calls) == 1  # fetched, but no fabrication without numeric fields


def test_marketplace_pass_unchanged_and_capped_at_8(monkeypatch):
    # PRESERVE: the marketplace qualification pass keeps its own behavior —
    # marketplace URLs still fetched, still bounded at MAX_URLS.
    calls = []

    def fake_get(url, headers=None, timeout=6):
        calls.append(url)
        return FakeResponse(status_code=200, text=COMMERCIAL_HTML)

    monkeypatch.setattr(pe_module, "_http_get", fake_get)
    evidence = [
        _evidence(f"https://shop{i}.gumroad.com/l/p", 0.5)
        for i in range(10)
    ]
    provider = pe_module.PageEnrichmentProvider()
    result = provider.collect("demand", evidence=evidence)
    assert pe_module.MAX_URLS == 8
    assert len(calls) == 8
    assert len(result) == 8


def test_total_fetches_bounded_at_13_with_mixed_evidence(monkeypatch):
    # Boundedness of the whole run: 10 marketplace + 8 non-marketplace items
    # produce at most MAX_URLS + MAX_NON_MARKETPLACE_URLS fetches.
    calls = []

    def fake_get(url, headers=None, timeout=6):
        calls.append(url)
        return FakeResponse(status_code=200, text=COMMERCIAL_HTML)

    monkeypatch.setattr(pe_module, "_http_get", fake_get)
    evidence = [
        _evidence(f"https://shop{i}.gumroad.com/l/p", 0.5) for i in range(10)
    ] + [
        _evidence(f"https://blog{i}.test/post", float(i) / 10) for i in range(8)
    ]
    provider = pe_module.PageEnrichmentProvider()
    provider.collect("demand", evidence=evidence)
    assert len(calls) == pe_module.MAX_URLS + pe_module.MAX_NON_MARKETPLACE_URLS == 13