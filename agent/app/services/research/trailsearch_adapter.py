"""TrailSearch adapter - SearXNG search via the JSON API."""
import asyncio
import json
import re

import httpx

from app.nodes.research.candidate_scoring import relevance_terms
from app.services.research.commercial_extraction import extract_commercial_info
from app.services.research.url_dedup import normalized_url_key

# Retry/backoff for SearXNG failures. Any failure of the search request (HTTP
# errors, timeouts, transport errors, or infrastructure errors such as a closed
# client or event loop) is treated as a provider outage and retried. Empty
# results on a 200 response are usually a rate-limited engine rather than a
# genuine "no results", so they are retried a bounded number of times.
_SEARCH_MAX_ATTEMPTS = 3
_SEARCH_BACKOFF_BASE_SECONDS = 2.0
_EMPTY_MAX_ATTEMPTS = 2


class TrailSearchProviderError(RuntimeError):
    """Exception raised when TrailSearch search fails."""
    pass


def _query_subject_terms(query):
    """Relevance terms from the query's first quoted subject phrase.

    Niche research queries carry the niche as a quoted phrase (see the research
    planner). Returns an empty set when the query has no quoted phrase, so
    queries without an explicit subject are never filtered; this preserves
    market_validation and the existing adapter behaviour.
    """
    match = re.search(r'"([^"]+)"', query or "")
    if not match:
        return frozenset()
    return frozenset(relevance_terms(match.group(1)))


def _is_result_relevant(result, subject_terms):
    """True when any subject term is a significant token of the result's
    title+body. Empty subject_terms keeps the result (no filter applied).

    Generic engine results that share no significant token with the quoted
    subject (template-site pages, search-engine homepages, unrelated shops)
    are therefore excluded from evidence.
    """
    if not subject_terms:
        return True
    result_terms = relevance_terms(
        f"{result.get('title', '')} {result.get('body', '')}"
    )
    return bool(subject_terms & result_terms)


def get_trailsearch_client(searxng_url: str = "http://localhost:8081"):
    """Create an httpx client configured for the SearXNG JSON API."""
    return httpx.AsyncClient(
        timeout=30.0,
        headers={"User-Agent": "ResearchAgent/1.0", "Accept": "application/json"}
    )


class TrailSearchAdapter:
    def __init__(self, searxng_url: str = "http://localhost:8081", web_providers=None):
        self.searxng_url = searxng_url.rstrip("/")
        self.client = get_trailsearch_client(searxng_url)
        # Opt-in web search providers (Tavily/Exa). Empty by default, so the
        # adapter behaviour is unchanged unless the flags are enabled.
        self.web_providers = list(web_providers or [])

    async def search(self, query, max_results: int = 5, language=None,
                     time_range=None, categories=None, engines=None):
        """Search one query string or a list of queries.

        The research worker passes the task's full query list. Previously the
        list was interpolated into the URL, so SearXNG never received a valid
        query and every research run collected zero evidence. Each query is
        now searched separately and results are deduplicated by URL.

        Early stop (R3-002): ``max_results`` is the sufficiency threshold for
        the whole search, not just a per-query cap. As soon as the merged set
        holds at least ``max_results`` unique results, no further queries are
        issued, so long query lists cannot waste SearXNG requests and trigger
        rate-limit/suspension. Queries still run while the total stays below
        the threshold, dedup and the response shape are unchanged.

        SearXNG query options (S2, research-wave-1 T1): ``language``,
        ``time_range``, ``categories`` and ``engines`` are sent when provided;
        absent/None values are omitted so the request stays backward
        compatible. ``engines`` is never hardcoded here — it is driven by the
        container's settings.yml (S3).
        """
        queries = query if isinstance(query, (list, tuple)) else [query]
        search_options = {
            "language": language,
            "time_range": time_range,
            "categories": categories,
            "engines": engines,
        }
        merged: list[dict] = []
        seen_urls: set[str] = set()
        for single_query in queries:
            batch = await self._provider_search(str(single_query), max_results)
            batch.extend(await self._search_single(
                str(single_query), max_results, search_options
            ))
            for item in batch:
                # S4 (research-wave-1 T2): shared normalized key — query-param
                # and fragment variants of the same URL collapse here too.
                key = normalized_url_key(item.get("url", ""))
                if key and key not in seen_urls:
                    seen_urls.add(key)
                    merged.append(item)
            if len(merged) >= max_results:
                break
        return merged

    async def _provider_search(self, query: str, max_results: int):
        """Query the opt-in web providers and apply the relevance filter.

        Providers run before SearXNG so their higher-quality results are kept
        when the early-stop threshold is reached. Any provider failure (HTTP,
        budget, outage) degrades to the SearXNG-only path: SearXNG+bing is the
        colchón and must never be starved by a provider problem.
        """
        batch = []
        for provider in self.web_providers:
            try:
                batch.extend(await provider.search(query, max_results))
            except Exception as exc:
                print(
                    f"Web search provider '{getattr(provider, 'name', '?')}' failed "
                    f"for query '{query}': {str(exc)[:100]} — falling back to SearXNG"
                )
        subject_terms = _query_subject_terms(query)
        if subject_terms:
            batch = [r for r in batch if _is_result_relevant(r, subject_terms)]
        return batch

    async def _search_single(self, query: str, max_results: int = 5,
                             search_options: dict | None = None):
        """Search one query using the SearXNG JSON API.

        SearXNG's ``format=json`` returns a stable ``results[]`` array with
        ``title``, ``url``, ``content`` and a relevance ``score``. Parsing the
        structured response instead of scraping ``div.result_inner`` markup
        removes the fragility to markup changes and yields a real score the
        HTML parse could not provide.

        An empty result set on a 200 response is usually a rate-limited engine
        rather than a genuine "no results", so it is retried with backoff
        before being accepted. When the options queries stay empty, one final
        retry without any options fires before accepting "no results": an
        option filter can legitimately empty a productive query (e.g.
        time_range against an engine whose results carry no publishedDate),
        and the unoptioned retry degrades it gracefully.
        """
        for attempt in range(1, _EMPTY_MAX_ATTEMPTS + 1):
            response = await self._fetch_with_retry(query, search_options)
            results = self._parse_search_response(response, query)
            if results:
                return results[:max_results]
            if attempt < _EMPTY_MAX_ATTEMPTS:
                await asyncio.sleep(
                    _SEARCH_BACKOFF_BASE_SECONDS * (2 ** (attempt - 1))
                )
        if search_options:
            response = await self._fetch_with_retry(query, None)
            results = self._parse_search_response(response, query)
            if results:
                return results[:max_results]
        return []

    def _parse_search_response(self, response, query: str):
        """Parse a SearXNG JSON response into result dicts."""
        try:
            data = json.loads(response.text)
            results = []
            seen_urls = set()

            for item in data.get("results", []):
                url = str(item.get("url", "")).strip()
                title = str(item.get("title", "")).strip()
                if not url or not title:
                    continue
                # Only accept external links (not internal page navigation)
                if url.startswith(("#", "javascript:", "mailto:")):
                    continue
                # S4: normalized key so query/fragment variants within one
                # response collapse as well.
                url_key = normalized_url_key(url)
                if url_key in seen_urls:
                    continue
                seen_urls.add(url_key)

                content_full = str(item.get("content", ""))
                results.append({
                    "url": url,
                    "title": title[:200],
                    "body": content_full[:500],
                    "score": item.get("score"),
                    "published_date": item.get("publishedDate"),
                    "commercial": extract_commercial_info(content_full, url),
                })

            subject_terms = _query_subject_terms(query)
            if subject_terms:
                results = [
                    r for r in results if _is_result_relevant(r, subject_terms)
                ]

            return results

        except Exception as exc:
            error_msg = str(exc)
            print(f"TrailSearch parse error for query '{query}': {error_msg[:100]}")
            return []

    async def _fetch_with_retry(self, query: str, search_options: dict | None = None):
        """GET /search with exponential backoff on failures.

        Any failure of the request (network, HTTP status, or infrastructure
        errors) is retried. Raises TrailSearchProviderError once the provider is
        unavailable after all attempts, so callers can tell a provider outage
        apart from a query that simply returned no results. A raw exception is
        never allowed to escape and crash the research worker.
        """
        params = {"q": query, "format": "json"}
        # S2 (research-wave-1 T1): optional SearXNG query params. Absent/None
        # values are omitted so the request stays backward compatible.
        for name in ("language", "time_range", "categories", "engines"):
            value = (search_options or {}).get(name)
            if value is not None:
                params[name] = value

        last_error: Exception | None = None
        for attempt in range(1, _SEARCH_MAX_ATTEMPTS + 1):
            try:
                response = await self.client.get(
                    f"{self.searxng_url}/search",
                    params=params,
                    timeout=30.0
                )

                if response.status_code != 200:
                    raise TrailSearchProviderError(
                        f"SearXNG returned HTTP {response.status_code}"
                    )

                return response
            except Exception as exc:
                # Treat any request failure as a provider outage. This keeps a
                # raw infrastructure error (e.g. a closed httpx client or event
                # loop) from escaping as an unhandled exception; it becomes a
                # TrailSearchProviderError the research worker records.
                last_error = exc
                print(
                    f"TrailSearch attempt {attempt}/{_SEARCH_MAX_ATTEMPTS} "
                    f"for query '{query}' failed: {str(exc)[:100]}"
                )
                if attempt < _SEARCH_MAX_ATTEMPTS:
                    await asyncio.sleep(
                        _SEARCH_BACKOFF_BASE_SECONDS * (2 ** (attempt - 1))
                    )
        raise TrailSearchProviderError(
            f"SearXNG search failed after {_SEARCH_MAX_ATTEMPTS} attempts "
            f"for query '{query}': {last_error}"
        )


def get_trailsearch_adapter(searxng_url: str = "http://localhost:8081", web_providers=None):
    return TrailSearchAdapter(searxng_url=searxng_url, web_providers=web_providers)