"""TrailSearch adapter - Fixed version with less filtering."""
import httpx
from bs4 import BeautifulSoup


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

    async def search(self, query: str, max_results: int = 5):
        try:
            response = await self.client.get(
                f"{self.searxng_url}/search?q={query}",
                timeout=30.0
            )

            if response.status_code != 200:
                raise Exception(f"SearXNG returned HTTP {response.status_code}")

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

            return results[:max_results]

        except Exception as exc:
            error_msg = str(exc)
            print(f"TrailSearch error for query '{query}': {error_msg[:100]}")
            return []


def get_trailsearch_adapter(searxng_url: str = "http://localhost:8081"):
    return TrailSearchAdapter(searxng_url=searxng_url)

