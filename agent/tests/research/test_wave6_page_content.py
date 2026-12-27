"""Wave 6 T1 (S1): deep-scraping page text layer.

``fetch_page_text`` fetches a URL with a browser-like User-Agent and a short
timeout, extracts clean text via trafilatura (markdown), and falls back to
requests + tag stripping when trafilatura fails or returns nothing. The
sacred rule: ANY network failure returns ``None`` — nothing raises into the
caller. A per-run cache (module dict keyed url+timeout, or an injected dict)
avoids re-fetching the same URL.
"""
import logging
from types import SimpleNamespace

import pytest
import trafilatura

from app.services.research import page_content


PRODUCT_HTML = """<html><head><title>Plantilla Canva Repostería</title>
<style>.btn{color:red}</style><script>var tracking = 1;</script></head>
<body><main>
<h1>Plantilla Canva Repostería</h1>
<p>Precio: $12 USD</p>
<p>Rating: 4.8 con 132 reviews</p>
<p>Descargá la plantilla y empezá a vender hoy mismo.</p>
</main></body></html>"""

BLOG_HTML = """<html><head><title>Blog</title></head><body><article>
<h2>Cómo vender plantillas digitales</h2>
<p>El primer paso es elegir un nicho rentable y validar la demanda.</p>
<p>Muchos vendedores se quejan de que Gumroad no trae tráfico propio.</p>
</article></body></html>"""


@pytest.fixture(autouse=True)
def _clear_run_cache():
    """Isolate the module-level run cache between tests."""
    page_content._RUN_CACHE.clear()
    yield
    page_content._RUN_CACHE.clear()


def _response(status_code=200, text=""):
    return SimpleNamespace(status_code=status_code, text=text)


def _ok_get(html, status_code=200):
    return lambda url, headers=None, timeout=None: _response(status_code, html)


def _spy_get(counter, response):
    def fake(url, headers=None, timeout=None):
        counter.append((url, timeout))
        return response
    return fake


def _fake_trafilatura(monkeypatch, result, capture=None):
    def fake_extract(html, **kwargs):
        if capture is not None:
            capture["html"] = html
            capture["kwargs"] = kwargs
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(trafilatura, "extract", fake_extract)


# ---------------------------------------------------------------------------
# 1. Happy path: trafilatura markdown output is used verbatim
# ---------------------------------------------------------------------------

def test_trafilatura_markdown_output_is_used(monkeypatch):
    capture = {}
    _fake_trafilatura(monkeypatch, "# Plantilla\n\nPrecio: $12 USD\n", capture=capture)
    monkeypatch.setattr(page_content, "_http_get", _ok_get(PRODUCT_HTML))

    result = page_content.fetch_page_text("https://example.com/product")

    assert result == "# Plantilla\n\nPrecio: $12 USD\n"
    assert capture["html"] == PRODUCT_HTML
    assert capture["kwargs"].get("output_format") == "markdown"


def test_fetch_uses_browser_user_agent_and_short_timeout(monkeypatch):
    captured = {}

    def fake_get(url, headers=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["timeout"] = timeout
        return _response(200, PRODUCT_HTML)

    _fake_trafilatura(monkeypatch, "texto")
    monkeypatch.setattr(page_content, "_http_get", fake_get)

    page_content.fetch_page_text("https://example.com/p", timeout=7)

    assert captured["url"] == "https://example.com/p"
    assert captured["timeout"] == 7
    assert "Mozilla" in captured["headers"]["User-Agent"]


def test_default_timeout_and_char_cap(monkeypatch):
    assert page_content.DEFAULT_TIMEOUT == 15
    assert page_content.DEFAULT_MAX_CHARS == 12000


# ---------------------------------------------------------------------------
# 2. Fallback: trafilatura failure or empty output -> requests+strip pattern
# ---------------------------------------------------------------------------

def test_trafilatura_exception_falls_back_to_tag_stripping(monkeypatch):
    _fake_trafilatura(monkeypatch, RuntimeError("boom"))
    monkeypatch.setattr(page_content, "_http_get", _ok_get(PRODUCT_HTML))

    result = page_content.fetch_page_text("https://example.com/product")

    assert result is not None
    assert "Plantilla Canva Repostería" in result
    assert "$12 USD" in result
    assert "4.8" in result


def test_trafilatura_empty_output_falls_back_to_tag_stripping(monkeypatch):
    _fake_trafilatura(monkeypatch, "")
    monkeypatch.setattr(page_content, "_http_get", _ok_get(BLOG_HTML))

    result = page_content.fetch_page_text("https://example.com/blog")

    assert result is not None
    assert "elegir un nicho rentable" in result


def test_trafilatura_none_output_falls_back_to_tag_stripping(monkeypatch):
    _fake_trafilatura(monkeypatch, None)
    monkeypatch.setattr(page_content, "_http_get", _ok_get(BLOG_HTML))

    result = page_content.fetch_page_text("https://example.com/blog")

    assert result is not None
    assert "Gumroad no trae tráfico propio" in result


# ---------------------------------------------------------------------------
# 3. Sacred fallback: network/HTTP failures -> None, never raise
# ---------------------------------------------------------------------------

def test_connection_error_returns_none_without_raising(monkeypatch, caplog):
    def broken_get(url, headers=None, timeout=None):
        raise ConnectionError("connection refused")

    monkeypatch.setattr(page_content, "_http_get", broken_get)
    with caplog.at_level(logging.WARNING, logger="app.services.research.page_content"):
        result = page_content.fetch_page_text("https://example.com/dead")

    assert result is None
    assert any(record.levelno == logging.WARNING for record in caplog.records)


def test_non_200_status_returns_none(monkeypatch):
    _fake_trafilatura(monkeypatch, "no debería usarse")
    monkeypatch.setattr(page_content, "_http_get", _ok_get("", status_code=404))

    assert page_content.fetch_page_text("https://example.com/missing") is None


def test_empty_page_text_returns_none(monkeypatch):
    _fake_trafilatura(monkeypatch, "")
    monkeypatch.setattr(page_content, "_http_get", _ok_get("<html><body></body></html>"))

    assert page_content.fetch_page_text("https://example.com/empty") is None


# ---------------------------------------------------------------------------
# 4. Character cap
# ---------------------------------------------------------------------------

def test_result_is_capped_to_max_chars(monkeypatch):
    _fake_trafilatura(monkeypatch, "x" * 20000)
    monkeypatch.setattr(page_content, "_http_get", _ok_get(PRODUCT_HTML))

    result = page_content.fetch_page_text("https://example.com/product")

    assert len(result) == page_content.DEFAULT_MAX_CHARS


def test_custom_max_chars_is_honored(monkeypatch):
    _fake_trafilatura(monkeypatch, "x" * 500)
    monkeypatch.setattr(page_content, "_http_get", _ok_get(PRODUCT_HTML))

    result = page_content.fetch_page_text("https://example.com/product", max_chars=50)

    assert len(result) == 50


# ---------------------------------------------------------------------------
# 5. Cache per URL within the run
# ---------------------------------------------------------------------------

def test_explicit_cache_dict_avoids_second_fetch(monkeypatch):
    counter = []
    monkeypatch.setattr(page_content, "_http_get", _spy_get(counter, _response(200, PRODUCT_HTML)))
    _fake_trafilatura(monkeypatch, "texto cacheable")

    cache = {}
    first = page_content.fetch_page_text("https://example.com/p", cache=cache)
    second = page_content.fetch_page_text("https://example.com/p", cache=cache)

    assert first == second == "texto cacheable"
    assert len(counter) == 1, "same URL must not be fetched twice with the same cache"
    assert cache, "the injected cache must hold the fetched text"


def test_module_run_cache_used_by_default(monkeypatch):
    counter = []
    monkeypatch.setattr(page_content, "_http_get", _spy_get(counter, _response(200, PRODUCT_HTML)))
    _fake_trafilatura(monkeypatch, "texto del run")

    first = page_content.fetch_page_text("https://example.com/p")
    second = page_content.fetch_page_text("https://example.com/p")

    assert first == second == "texto del run"
    assert len(counter) == 1, "module-level run cache must dedupe the URL"


def test_failures_are_not_cached(monkeypatch):
    counter = []

    def broken_get(url, headers=None, timeout=None):
        counter.append(url)
        raise ConnectionError("dead")

    monkeypatch.setattr(page_content, "_http_get", broken_get)

    assert page_content.fetch_page_text("https://example.com/dead") is None
    assert page_content.fetch_page_text("https://example.com/dead") is None
    assert len(counter) == 2, "failed fetches must be retried, not cached"


def test_different_urls_are_cached_separately(monkeypatch):
    counter = []
    monkeypatch.setattr(page_content, "_http_get", _spy_get(counter, _response(200, PRODUCT_HTML)))
    _fake_trafilatura(monkeypatch, "texto")

    page_content.fetch_page_text("https://example.com/a")
    page_content.fetch_page_text("https://example.com/b")
    page_content.fetch_page_text("https://example.com/a")

    assert [url for url, _ in counter] == [
        "https://example.com/a", "https://example.com/b"
    ]

# --- Wave 7 T3 (research-wave-7, S3): deterministic meta-tag facts -----------

META_HTML = """<html><head>
<meta property="product:price:amount" content="79.0">
<meta property="product:price:currency" content="USD">
</head><body><p>Un producto con precio renderizado en el servidor.</p></body></html>"""


def test_extract_meta_facts_product_price_tags():
    assert page_content.extract_meta_facts(META_HTML) == {
        "price": 79.0, "currency": "USD"}


def test_extract_meta_facts_og_price_fallback():
    html = ('<meta property="og:price:amount" content="12.5">'
            '<meta property="og:price:currency" content="EUR"><p>x</p>')
    assert page_content.extract_meta_facts(html) == {
        "price": 12.5, "currency": "EUR"}


def test_extract_meta_facts_none_without_price_tags():
    assert page_content.extract_meta_facts(
        "<html><body><p>nada</p></body></html>") is None


def test_extract_meta_facts_never_raises_on_garbage():
    garbage = "<meta property= product:price:amount content= >\x00<<<"
    assert page_content.extract_meta_facts(garbage) is None


def test_fetch_populates_meta_facts_cache(monkeypatch):
    url = "https://example.com/meta-cache-test-unique"
    assert page_content.meta_facts_for(url) is None
    monkeypatch.setattr(page_content, "_http_get", _ok_get(META_HTML))
    page_content.fetch_page_text(url)
    assert page_content.meta_facts_for(url) == {
        "price": 79.0, "currency": "USD"}


# --- Wave 7 T5 (research-wave-7, S5): best-effort 403 UA retry ---------------
# Probe live 2026: internal-pages.hotmart.com returns 403 to Chrome/124 but
# 200 (497 KB) to Firefox/126; some WAFs fingerprint the exact UA. One retry
# with a fallback UA; payhip.com/marketplace stays 403 for both (honest
# residual). Sacred: the retry never raises and still returns None on failure.


def _status_get(*statuses):
    """Seam returning one response per call, cycling through statuses."""
    calls = []

    def fake_get(url, headers=None, timeout=None):
        calls.append((url, headers or {}))
        status = statuses[min(len(calls) - 1, len(statuses) - 1)]
        if status == 200:
            return SimpleNamespace(status_code=200, text=META_HTML)
        return SimpleNamespace(status_code=status, text="forbidden")

    return fake_get, calls


def test_403_retries_with_fallback_user_agent(monkeypatch):
    fake_get, calls = _status_get(403, 200)
    monkeypatch.setattr(page_content, "_http_get", fake_get)
    url = "https://example.com/ua-retry-hit"
    result = page_content.fetch_page_text(url)
    assert result is not None
    assert len(calls) == 2
    assert calls[0][1]["User-Agent"] == page_content.USER_AGENT
    assert calls[1][1]["User-Agent"] == page_content.FALLBACK_USER_AGENT


def test_403_both_user_agents_fail_returns_none(monkeypatch):
    fake_get, calls = _status_get(403, 403)
    monkeypatch.setattr(page_content, "_http_get", fake_get)
    assert page_content.fetch_page_text(
        "https://example.com/ua-retry-miss") is None
    assert len(calls) == 2


def test_non_403_error_does_not_retry(monkeypatch):
    # PRESERVE: a 404 is final — no second fetch.
    fake_get, calls = _status_get(404)
    monkeypatch.setattr(page_content, "_http_get", fake_get)
    assert page_content.fetch_page_text(
        "https://example.com/ua-retry-404") is None
    assert len(calls) == 1
