"""Tests for the Jina Reader full-text enrichment connector (T1 / S1, S4).

The connector fetches full-page text for ARBITRARY evidence URLs (no
marketplace gate), caps how many URLs and how much text it keeps, and never
raises into the research run.
"""
import pytest

from app.services.research.connectors import jina_reader as module
from app.services.research.connectors.jina_reader import (
    DEFAULT_MAX_URLS,
    JINA_READER_URL,
    MAX_TEXT_CHARS,
    JinaReaderProvider,
    get_jina_provider,
)


class FakeResponse:
    def __init__(self, status_code=200, text=""):
        self.status_code = status_code
        self.text = text


@pytest.fixture
def capture(monkeypatch):
    """Record every fetch and return canned responses in order."""
    calls = []

    def _install(responses):
        def fake_http_get(url, headers=None, timeout=None):
            calls.append({"url": url, "headers": headers or {}, "timeout": timeout})
            item = responses[len(calls) - 1] if len(calls) <= len(responses) else responses[-1]
            if isinstance(item, Exception):
                raise item
            return item

        monkeypatch.setattr(module, "_http_get", fake_http_get)
        return calls

    return _install


def evidence_urls(count):
    return [
        {"url": f"https://blog{n}.example.com/post", "title": f"Post {n}"}
        for n in range(count)
    ]


def test_factory_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("RESEARCH_USE_JINA", raising=False)
    monkeypatch.delenv("JINA_API_KEY", raising=False)
    provider = get_jina_provider()
    assert provider.enabled is False
    assert provider.collect("gastronomia", evidence=evidence_urls(3)) == []


def test_factory_reads_flag_key_and_cap_from_env(monkeypatch):
    monkeypatch.setenv("RESEARCH_USE_JINA", "true")
    monkeypatch.setenv("JINA_API_KEY", "jina-test-key")
    monkeypatch.setenv("RESEARCH_JINA_MAX_URLS", "4")
    provider = get_jina_provider()
    assert provider.enabled is True
    assert provider.api_key == "jina-test-key"
    assert provider.max_urls == 4
    assert DEFAULT_MAX_URLS == 8


def test_collect_fetches_arbitrary_url_without_marketplace_gate(monkeypatch, capture):
    monkeypatch.setenv("RESEARCH_USE_JINA", "true")
    monkeypatch.delenv("JINA_API_KEY", raising=False)
    calls = capture([FakeResponse(200, "Full page text about home cooks and budgets.")])
    provider = get_jina_provider()

    items = provider.collect("gastronomia", evidence=evidence_urls(1))

    assert len(calls) == 1
    assert calls[0]["url"] == JINA_READER_URL + "https://blog0.example.com/post"
    assert len(items) == 1
    assert items[0]["evidence_type"] == "reader_extract"
    assert items[0]["source_type"] == "reader_extract"
    assert items[0]["url"] == "https://blog0.example.com/post"
    assert "Full page text" in items[0]["observation"]


def test_collect_caps_kept_text_length(monkeypatch, capture):
    monkeypatch.setenv("RESEARCH_USE_JINA", "true")
    calls = capture([FakeResponse(200, "x" * (MAX_TEXT_CHARS + 50000))])
    provider = get_jina_provider()

    items = provider.collect("gastronomia", evidence=evidence_urls(1))

    assert len(items) == 1
    assert len(items[0]["observation"]) <= MAX_TEXT_CHARS


def test_collect_dedupes_urls(monkeypatch, capture):
    monkeypatch.setenv("RESEARCH_USE_JINA", "true")
    calls = capture([FakeResponse(200, "text")])
    provider = get_jina_provider()
    evidence = [
        {"url": "https://dup.example.com/a?x=1", "title": "A"},
        {"url": "https://dup.example.com/a", "title": "A"},
    ]

    items = provider.collect("gastronomia", evidence=evidence)

    assert len(calls) == 1
    assert len(items) == 1


def test_collect_respects_max_urls(monkeypatch, capture):
    monkeypatch.setenv("RESEARCH_USE_JINA", "true")
    monkeypatch.setenv("RESEARCH_JINA_MAX_URLS", "3")
    calls = capture([FakeResponse(200, "text")])
    provider = get_jina_provider()

    items = provider.collect("gastronomia", evidence=evidence_urls(10))

    assert len(calls) == 3
    assert len(items) == 3


def test_collect_degrades_when_no_url_can_be_fetched(monkeypatch, capture):
    monkeypatch.setenv("RESEARCH_USE_JINA", "true")
    capture([FakeResponse(500, "boom")])
    provider = get_jina_provider()

    items = provider.collect("gastronomia", evidence=evidence_urls(1))

    assert len(items) == 1
    assert items[0]["data_mode"] == "degraded"
    assert "HTTP 500" in items[0]["observation"]


def test_collect_degrades_on_fetch_exception(monkeypatch, capture):
    monkeypatch.setenv("RESEARCH_USE_JINA", "true")
    capture([RuntimeError("network down")])
    provider = get_jina_provider()

    items = provider.collect("gastronomia", evidence=evidence_urls(1))

    assert len(items) == 1
    assert items[0]["data_mode"] == "degraded"
    assert items[0]["source_metadata"]["degraded"] is True
    assert "network down" in items[0]["observation"]


def test_provenance_records_fetch_method_and_char_count(monkeypatch, capture):
    monkeypatch.setenv("RESEARCH_USE_JINA", "true")
    capture([FakeResponse(200, "y" * 120)])
    provider = get_jina_provider()

    items = provider.collect("gastronomia", evidence=evidence_urls(1))

    provenance = items[0]["source_metadata"]["provenance"]
    assert provenance["method"] == "jina_reader"
    assert provenance["fetched_url"] == "https://blog0.example.com/post"
    assert provenance["text_chars"] == 120


def test_api_key_is_sent_as_bearer_header(monkeypatch, capture):
    monkeypatch.setenv("RESEARCH_USE_JINA", "true")
    monkeypatch.setenv("JINA_API_KEY", "jina-secret")
    calls = capture([FakeResponse(200, "text")])
    provider = get_jina_provider()

    provider.collect("gastronomia", evidence=evidence_urls(1))

    assert calls[0]["headers"].get("Authorization") == "Bearer jina-secret"