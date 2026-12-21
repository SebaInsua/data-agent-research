"""Web search providers (Tavily, Exa) merged into the research search.

Feature evidence-sources-v2 (T2/S2): Tavily replaces the dying `google cse`
engine as the primary provider and Exa adds semantic search. Both are opt-in
(flag + API key) and carry a monthly query budget so the free tiers are never
overspent. SearXNG+bing remains the fallback: provider failures and budget
exhaustion degrade to the existing SearXNG-only behaviour.

Result dicts keep the exact shape the adapter already produces for SearXNG
(`url`, `title`, `body`, `score`, `published_date`, `commercial`) so the rest
of the pipeline is unchanged.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.services.research.commercial_extraction import extract_commercial_info

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
EXA_SEARCH_URL = "https://api.exa.ai/search"
# Leave headroom below the 1000-credit Tavily free tier and the ~$10 Exa tier.
DEFAULT_MONTHLY_BUDGET = 900
_BODY_CAP = 500
_TITLE_CAP = 200
_EXA_TEXT_MAX_CHARACTERS = 1500


class WebSearchProviderError(RuntimeError):
    """Provider outage, HTTP failure or unexpected response shape."""
    pass


class SearchBudget:
    """Monthly per-provider query budget persisted to a JSON file.

    Counts are stored as ``{provider: {YYYY-MM: n}}`` so a new month starts
    fresh and the budget survives process restarts — the free tiers are
    monthly, and the research agent restarts often during development.
    """

    def __init__(self, path, month=None):
        self.path = Path(path)
        self.month = month or datetime.now(timezone.utc).strftime("%Y-%m")
        self._data = self._load()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def used(self, provider):
        return int(self._data.get(provider, {}).get(self.month, 0))

    def try_consume(self, provider, limit):
        """Reserve one query for this month. Returns False when the monthly
        limit is already reached (the caller must then skip the provider).

        The reservation happens before the request so concurrent runs cannot
        collectively overshoot the free tier; a failed request still counts.
        """
        if self.used(provider) >= limit:
            return False
        counts = self._data.setdefault(provider, {})
        counts[self.month] = counts.get(self.month, 0) + 1
        self._save()
        return True

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh)
        os.replace(tmp, self.path)


class _HttpSearchProvider:
    """Shared POST-based search provider: budget gate, request, parse."""

    name = ""
    url = ""

    def __init__(self, api_key, budget, limit=DEFAULT_MONTHLY_BUDGET,
                 client=None, timeout=30.0):
        self.api_key = api_key or ""
        self.budget = budget
        self.limit = limit
        self.timeout = timeout
        self._client = client

    @property
    def enabled(self):
        return bool(self.api_key)

    def _headers(self):
        raise NotImplementedError

    def _payload(self, query, max_results):
        raise NotImplementedError

    def _parse(self, data):
        raise NotImplementedError

    async def search(self, query, max_results=5):
        """Search one query. Returns [] when disabled or budget-exhausted, so
        the adapter degrades to SearXNG-only without special-casing."""
        if not self.enabled:
            return []
        if not self.budget.try_consume(self.name, self.limit):
            print(
                f"{self.name} search skipped: monthly budget exhausted "
                f"({self.limit} queries)"
            )
            return []

        client = self._client
        owns_client = client is None
        if owns_client:
            client = httpx.AsyncClient(timeout=self.timeout)
        try:
            response = await client.post(
                self.url,
                headers=self._headers(),
                json=self._payload(str(query), max_results),
            )
            if response.status_code != 200:
                raise WebSearchProviderError(
                    f"{self.name} returned HTTP {response.status_code}"
                )
            return self._parse(response.json())
        except WebSearchProviderError:
            raise
        except Exception as exc:
            raise WebSearchProviderError(
                f"{self.name} search failed: {str(exc)[:100]}"
            ) from exc
        finally:
            if owns_client:
                await client.aclose()


class TavilySearchProvider(_HttpSearchProvider):
    """Tavily search API (Bearer auth). Replaces the `google cse` engine."""

    name = "tavily"
    url = TAVILY_SEARCH_URL

    def _headers(self):
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _payload(self, query, max_results):
        return {"query": query, "max_results": max_results}

    def _parse(self, data):
        results = []
        for item in data.get("results", []):
            url = str(item.get("url", "")).strip()
            title = str(item.get("title", "")).strip()
            if not url or not title:
                continue
            content = str(item.get("content", ""))
            results.append({
                "url": url,
                "title": title[:_TITLE_CAP],
                "body": content[:_BODY_CAP],
                "score": item.get("score"),
                "published_date": item.get("published_date"),
                "commercial": extract_commercial_info(content, url),
            })
        return results


class ExaSearchProvider(_HttpSearchProvider):
    """Exa neural search API (x-api-key auth). Semantic complement to Tavily."""

    name = "exa"
    url = EXA_SEARCH_URL

    def _headers(self):
        return {"x-api-key": self.api_key, "Content-Type": "application/json"}

    def _payload(self, query, max_results):
        return {
            "query": query,
            "numResults": max_results,
            "contents": {"text": {"maxCharacters": _EXA_TEXT_MAX_CHARACTERS}},
        }

    def _parse(self, data):
        results = []
        for item in data.get("results", []):
            url = str(item.get("url", "")).strip()
            title = str(item.get("title", "")).strip()
            if not url or not title:
                continue
            text = str(item.get("text", ""))
            results.append({
                "url": url,
                "title": title[:_TITLE_CAP],
                "body": text[:_BODY_CAP],
                "score": item.get("score"),
                "published_date": item.get("publishedDate"),
                "commercial": extract_commercial_info(text, url),
            })
        return results