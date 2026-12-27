"""Wave-9 T7c (audit gap 2): error cases nobody tested.

The audit (docs/audit-research-quality-2026-12-25.md §4 item 2) flagged
timeout/empty error cases without tests. llm_planner and fact_extraction
turned out to be fully covered (wave-5/wave-6 suites); the remaining holes
pinned here:

1. ``HotmartCategoriesProvider._fetch_category`` at the ``requests`` level
   (wave-8 mocked the seam itself, never the HTTP contract): 200 passthrough,
   non-200 raising through ``raise_for_status``, timeout propagating into
   ``_collect``'s degraded evidence.
2. ``extract_commercial_info`` with empty/None/garbage text and unknown URLs.
"""
import requests

import pytest

from app.services.research.commercial_extraction import extract_commercial_info
from app.services.research.connectors import hotmart_categories as hm


class _FakeResponse:
    def __init__(self, text="", status_code=200):
        self.text = text
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error", response=self)


def _provider():
    return hm.HotmartCategoriesProvider()


def test_fetch_category_200_returns_html(monkeypatch):
    monkeypatch.setattr(
        hm.requests, "get",
        lambda url, headers=None, timeout=None: _FakeResponse("<html>ok</html>"),
    )
    assert _provider()._fetch_category("culinaria") == "<html>ok</html>"


def test_fetch_category_non_200_raises_through_raise_for_status(monkeypatch):
    monkeypatch.setattr(
        hm.requests, "get",
        lambda url, headers=None, timeout=None: _FakeResponse("", status_code=500),
    )
    with pytest.raises(requests.HTTPError):
        _provider()._fetch_category("culinaria")


def test_fetch_category_timeout_degrades_with_error_detail(monkeypatch):
    def _boom(url, headers=None, timeout=None):
        raise requests.exceptions.ConnectTimeout("timed out")

    monkeypatch.setattr(hm.requests, "get", _boom)
    items = _provider()._collect(
        "area-a", market="electricistas", target_segment="electricistas y plomeros",
    )
    assert len(items) == 1
    degraded = items[0]
    assert degraded["data_mode"] == "degraded"
    assert degraded["source_metadata"]["degraded"] is True
    assert "fetch_error" in str(degraded["source_metadata"]["reason"])


def test_commercial_empty_text_yields_marketplace_only():
    info = extract_commercial_info("", "https://hotmart.com/es/marketplace/x")
    assert info["marketplace"] == "Hotmart"
    assert info["price"] is None
    assert info["currency"] is None
    assert info["sales_count"] is None
    assert info["reviews_count"] is None


def test_commercial_none_text_does_not_crash():
    info = extract_commercial_info(None, "https://hotmart.com/x")
    assert info["price"] is None
    assert info["sales_count"] is None


def test_commercial_garbage_text_yields_nothing():
    info = extract_commercial_info("zzz 999 bla 000", "https://example.com/p")
    assert info == {
        "marketplace": None,
        "price": None,
        "currency": None,
        "sales_count": None,
        "reviews_count": None,
    }


def test_commercial_url_without_known_marketplace_is_none():
    info = extract_commercial_info("R$ 10,00", "https://example.com/x")
    assert info["marketplace"] is None
    assert info["price"] == 10.0


def test_commercial_none_url_does_not_crash():
    info = extract_commercial_info("R$ 10,00", None)
    assert info["marketplace"] is None
    assert info["price"] == 10.0