"""Jina Reader full-text enrichment connector (T1 / S1, S4).

Web evidence is a ~150-char SearXNG snippet, which is the root cause of the
documented weaknesses: the snippet rarely names the target country (geographic
coverage 0/N) and rarely carries the niche terms. Jina Reader returns the full
page text for ARBITRARY URLs, with no marketplace-domain gate.

The free tier works without an API key; a key only raises the rate limit. Caps
are mandatory because one probed page returned 434k chars. Nothing raises into
the research run: an unreachable source becomes one provenance-marked note.
"""
import os

from app.services.research.connectors.base import EvidenceProvider, make_evidence

JINA_READER_URL = "https://r.jina.ai/"
USER_AGENT = "ResearchAgent/1.0"
REQUEST_TIMEOUT = 20
DEFAULT_MAX_URLS = 8
# Bound the stored text: a probed page returned 434k chars.
MAX_TEXT_CHARS = 6000


def _http_get(url, headers=None, timeout=REQUEST_TIMEOUT):
    """Single HTTP seam so tests can monkeypatch it deterministically."""
    import requests
    return requests.get(url, headers=headers, timeout=timeout)


def _env_flag(name):
    return os.getenv(name, "").strip().lower() in ("1", "true", "yes", "on")


def get_jina_provider(timeout=REQUEST_TIMEOUT):
    """Build a Jina Reader provider from environment settings (opt-in)."""
    try:
        max_urls = int(os.getenv("RESEARCH_JINA_MAX_URLS", DEFAULT_MAX_URLS))
    except ValueError:
        max_urls = DEFAULT_MAX_URLS
    return JinaReaderProvider(
        api_key=os.getenv("JINA_API_KEY", ""),
        max_urls=max_urls,
        enabled=_env_flag("RESEARCH_USE_JINA"),
        timeout=timeout,
    )


class JinaReaderProvider(EvidenceProvider):
    """Fetch full-page text through Jina Reader for arbitrary evidence URLs."""

    name = "jina_reader"
    evidence_type = "reader_extract"
    source_type = "reader_extract"

    def __init__(self, api_key="", max_urls=DEFAULT_MAX_URLS, enabled=False,
                 timeout=REQUEST_TIMEOUT):
        self.api_key = api_key or ""
        self.max_urls = max(1, int(max_urls or DEFAULT_MAX_URLS))
        self.enabled = enabled
        self._timeout = timeout

    def _headers(self):
        headers = {"User-Agent": USER_AGENT, "Accept": "text/plain"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None) -> list:
        if not self.enabled:
            return []  # disabled by design; not a degraded failure
        results = []
        failures = []
        seen = set()
        for item in (evidence or []):
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            key = url.lower().split("?")[0].rstrip("/")
            if key in seen:
                continue
            seen.add(key)
            if len(seen) > self.max_urls:
                break
            enriched, failure = self._enrich(area, item, url)
            if enriched is not None:
                results.append(enriched)
            elif failure is not None:
                failures.append(failure)
        if not results and failures:
            reason, detail = failures[0]
            return [self.degraded(area, reason=reason, detail=detail)]
        return results

    def _enrich(self, area, item, url):
        """Return ``(evidence, None)`` on success, ``(None, (reason, detail))`` on failure."""
        try:
            response = _http_get(
                JINA_READER_URL + url,
                headers=self._headers(),
                timeout=self._timeout,
            )
        except Exception as exc:  # unreachable source: recorded, never raised
            return None, (type(exc).__name__, str(exc)[:200])
        status = getattr(response, "status_code", None)
        if status != 200:
            return None, (f"HTTP {status}", "")
        try:
            text = (getattr(response, "text", "") or "").strip()
        except Exception:
            return None, ("UnreadableResponse", "")
        if not text:
            return None, ("EmptyResponse", "")
        text = text[:MAX_TEXT_CHARS]
        title = str(item.get("title") or "").strip() or url
        return make_evidence(
            area,
            source=url,
            url=url,
            title=title,
            observation=text,
            evidence_type=self.evidence_type,
            source_type=self.source_type,
            confidence="medium",
            data_mode=None,
            source_metadata={
                "provider": self.name,
                "text": text,
                "provenance": {
                    "method": "jina_reader",
                    "fetched_url": url,
                    "text_chars": len(text),
                    "note": "full page text via Jina Reader, not the search snippet",
                },
            },
        ), None


__all__ = [
    "DEFAULT_MAX_URLS",
    "JINA_READER_URL",
    "JinaReaderProvider",
    "MAX_TEXT_CHARS",
    "get_jina_provider",
]