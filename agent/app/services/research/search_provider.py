
from typing import Any

from tavily import TavilyClient

from app.core.config import get_settings


class SearchProviderError(RuntimeError):
    pass


class TavilySearchProvider:
    """Search adapter using Tavily API."""

    def __init__(self, api_key: str):
        self.client = TavilyClient(api_key=api_key)

    def search(
        self,
        query: str,
        max_results: int = 5
    ) -> list[dict[str, Any]]:

        try:
            response = self.client.search(
                query=query,
                search_depth="basic",
                max_results=max_results
            )

            normalized = []

            for item in response.get("results", []):
                url = item.get("url") or ""
                title = item.get("title") or ""
                body = item.get("content") or ""

                if url and title:
                    normalized.append({
                        "url": url,
                        "title": title,
                        "body": body,
                        "score": item.get("score"),
                        "published_date": item.get("published_date"),
                        "favicon": item.get("favicon"),
                    })

            return normalized

        except Exception as exc:
            raise SearchProviderError(
                f"Falló Tavily para '{query}': {exc}"
            ) from exc


class DuckDuckGoSearchProvider:
    """Alternative public-web search adapter."""

    def search(
        self,
        query: str,
        max_results: int = 5
    ) -> list[dict[str, Any]]:

        try:
            from ddgs import DDGS

            with DDGS() as client:
                results = client.text(
                    query,
                    max_results=max_results
                )

                normalized = []

                for item in results or []:
                    url = item.get("href") or item.get("url") or ""
                    title = item.get("title") or ""
                    body = item.get("body") or item.get("snippet") or ""

                    if url and title:
                        normalized.append({
                            "url": url,
                            "title": title,
                            "body": body,
                            "score": None,
                            "published_date": None,
                            "favicon": None,
                        })

                return normalized

        except Exception as exc:
            raise SearchProviderError(
                f"Falló DuckDuckGo para '{query}': {exc}"
            ) from exc


def get_search_provider():
    settings = get_settings()

    if settings.TAVILY_API_KEY:
        return TavilySearchProvider(settings.TAVILY_API_KEY)

    return DuckDuckGoSearchProvider()
