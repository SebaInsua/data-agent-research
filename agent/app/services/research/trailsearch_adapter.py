"""TrailSearch adapter - Fixed version with less filtering."""
import asyncio

import httpx
from bs4 import BeautifulSoup

# Retry/backoff for SearXNG failures. Any failure of the search request (HTTP
# errors, timeouts, transport errors, or infrastructure errors such as a closed
# client or event loop) is treated as a provider outage and retried. Empty
# results on a 200 response are NOT retried: that is a legitimate "no results"
# outcome, not a provider outage.
_SEARCH_MAX_ATTEMPTS = 3
_SEARCH_BACKOFF_BASE_SECONDS = 2.0


class TrailSearchProviderError(RuntimeError):
    """Exception raised when TrailSearch search fails."""
    pass


def get_trailsearch_html_client(searxng_url: str = "http://localhost:8081"):
    return httpx.AsyncClient(
        timeout=30.0,
        headers={"User-Agent": "ResearchAgent/1.0", "Accept": "text/html"}
    )


class TrailSearchAdapter:
    def __init__(self, searxng_url: str = "http://localhost:8081"):
        self.searxng_url = searxng_url.rstrip("/")
        self.client = get_trailsearch_html_client(searxng_url)

    async def search(self, query, max_results: int = 5):
        """Search one query string or a list of queries.

        The research worker passes the task's full query list. Previously the
        list was interpolated into the URL, so SearXNG never received a valid
        query and every research run collected zero evidence. Each query is
        now searched separately and results are deduplicated by URL.
        """
        queries = query if isinstance(query, (list, tuple)) else [query]
        merged: list[dict] = []
        seen_urls: set[str] = set()
        for single_query in queries:
            results, _ = await self._search_single(str(single_query), max_results)
            for item in results:
                key = str(item.get("url", "")).lower().strip("/")
                if key and key not in seen_urls:
                    seen_urls.add(key)
                    merged.append(item)
        return merged

    async def _search_single(self, query: str, max_results: int = 5):
        response = await self._fetch_with_retry(query)
        try:
            soup = BeautifulSoup(response.text, "html.parser")

            # Get all result_inner divs
            results = []
            seen_urls = set()

            for elem in soup.select("div.result_inner"):
                # Extract title from h3
                h3 = elem.find('h3')
                if not h3:
                    continue

                title_text = h3.get_text(strip=True)
                if len(title_text) < 15:
                    continue

                raw_title = title_text.split("?")[0][:60].strip()

                # Extract href from link in the element
                url_elem = elem.find('a')
                if not url_elem:
                    continue

                href = url_elem.get("href", "").strip()

                # Only accept external links (not internal page navigation)
                if not href or href.startswith(("#", "javascript:", "mailto:")):
                    continue

                # Skip result pages from our own application
                if "?listado" in href or "/info/" in href or "/stats?" in href:
                    continue

                # Extract snippet
                try:
                    text_parts = [elem.get_text(strip=True)[:200]]
                    for sib in elem.find_next_siblings(1):
                        sib_text = sib.get_text(strip=True)[:150]
                        if len(sib_text) > 30:
                            text_parts.append(sib_text[:150])
                    snippet = " ".join(text_parts)[:400].strip()
                except Exception:
                    snippet = ""

                # Add result if not duplicate
                if href not in seen_urls and len(raw_title) > 20:
                    seen_urls.add(href)
                    results.append({
                        "url": href,
                        "title": raw_title,
                        "body": snippet[:500],
                        "score": None,
                        "published_date": None,
                    })

            return results[:max_results], seen_urls

        except Exception as exc:
            error_msg = str(exc)
            print(f"TrailSearch parse error for query '{query}': {error_msg[:100]}")
            return [], set()

    async def _fetch_with_retry(self, query: str):
        """GET /search with exponential backoff on failures.

        Any failure of the request (network, HTTP status, or infrastructure
        errors) is retried. Raises TrailSearchProviderError once the provider is
        unavailable after all attempts, so callers can tell a provider outage
        apart from a query that simply returned no results. A raw exception is
        never allowed to escape and crash the research worker.
        """
        last_error: Exception | None = None
        for attempt in range(1, _SEARCH_MAX_ATTEMPTS + 1):
            try:
                response = await self.client.get(
                    f"{self.searxng_url}/search",
                    params={"q": query},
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


def get_trailsearch_adapter(searxng_url: str = "http://localhost:8081"):
    return TrailSearchAdapter(searxng_url=searxng_url)