import re
import unicodedata
from functools import lru_cache
from datetime import datetime, timezone
from urllib.parse import urlparse
import asyncio

from app.graph.research.state import ResearchState
from app.services.research.search_provider import ProviderError, get_search_provider
from app.services.research.trailsearch_adapter import TrailSearchProviderError
try:
    from app.services.research.hotmart_mock import HotmartMockConnector
except ImportError:
    pass  # Conector no disponible, continuar sin él


_PROVIDER = get_search_provider()

# Constants for source classification
COMMUNITY_DOMAINS = ("reddit.com", "twitter.com", "facebook.com", "linkedin.com")
# Bestseller markers in path/query for demand-signal tagging (B2/S1), matched
# case/accent-insensitive via _strip_accents.
DEMAND_SIGNAL_MARKERS = (
    "best-sellers", "bestsellers", "mas-vendidos", "mas vendidos",
)
EXPERIENCE_PATTERN = re.compile(r"(?i)\b(experience|worked|employed|hired)\b.*?(resume|cv|portfolio)")
SEGMENT_PATTERN = re.compile(r"industry|market|company|platform|software|tool|service")
PROBLEM_PATTERN = re.compile(r"(?i)(problems|issues|challenges)\b")


def get_terms(text: str) -> list[str]:
    """Extract individual terms from text for pattern matching."""
    terms = [text]
    words = unicodedata.normalize("nfd", text).split()
    for word in words:
        if len(word) > 5 and re.match(r"^[a-z]+$", word.lower()):
            terms.append(word.lower())
    return list(dict.fromkeys(terms))


@lru_cache(maxsize=128)
def build_pattern(text: str) -> re.Pattern:
    """Build regex pattern from text using cached compilation."""
    words = get_terms(text)
    patterns = [rf"^{re.escape(w)}(\.\w+)?$" for w in words]
    return re.compile(" OR ".join(patterns))


def get_research_area(text: str) -> str:
    """Determine research area from query text."""
    if text.startswith("technology") or "software" in text.lower():
        return "industry_or_research"
    elif "business" in text.lower() or "finance" in text.lower():
        return "business_strategy"
    else:
        return "general"


def _strip_accents(text: str) -> str:
    """Lowercase and strip accents for case/accent-insensitive matching."""
    decomposed = unicodedata.normalize("NFD", text)
    without_marks = "".join(c for c in decomposed if not unicodedata.combining(c))
    return without_marks.lower()


def _is_demand_signal_url(url: str) -> bool:
    """Return True when the URL points at a demand-signal source (B2/S1):
    the trends.google.com hostname, or a bestseller marker in the path/query.
    Deterministic and case/accent-insensitive."""
    parsed = urlparse(url)
    hostname = (parsed.hostname or "").lower()
    if hostname == "trends.google.com" or hostname.endswith(".trends.google.com"):
        return True
    haystack = _strip_accents(f"{parsed.path}?{parsed.query}")
    return any(marker in haystack for marker in DEMAND_SIGNAL_MARKERS)


def _is_geo_relevant(text: str, geography: str | None) -> bool:
    """Return True when the target geography is mentioned in the evidence text."""
    if not geography:
        return False
    return _strip_accents(geography) in _strip_accents(text)


def _market_relevant(text: str, market: str | None, target_segment: str | None) -> bool:
    """Return True when the market or target segment is mentioned in the evidence text."""
    haystack = _strip_accents(text)
    for term in (market, target_segment):
        if term and _strip_accents(term) in haystack:
            return True
    return False


def _confidence_level(
    is_community: bool,
    search_score,
    market: str | None,
    target_segment: str | None,
    text: str,
) -> str:
    """Assign confidence from community signal, SearXNG score and market relevance.

    Community domains keep the strongest signal (high). For other sources the
    SearXNG relevance score is combined with a bonus when the market or target
    segment is mentioned, mapping the combined value to high/medium/low. This
    replaces the previous binary community-vs-not confidence with a finer
    relevance-aware scoring.
    """
    if is_community:
        return "high"
    combined = float(search_score or 0)
    if _market_relevant(text, market, target_segment):
        combined += 0.5
    if combined >= 1.0:
        return "high"
    if combined >= 0.5:
        return "medium"
    return "low"


async def research_worker(state: ResearchState) -> dict:
    """Execute research worker node, calling search provider asynchronously."""
    task = state["current_task"]
    area = task["area"]
    geography = state.get("geography")

    evidence = []
    errors = []

    try:
        # Execute async search against configured provider
        results = await _PROVIDER.search(
            task["queries"],
            state.get("max_results_per_query", 5),
        )
        
    except (ProviderError, TrailSearchProviderError) as exc:
        # Error recuperable del proveedor - agregar a errors[]
        error_msg = str(exc)[:200]
        errors.append(error_msg)
        results = []  # No buscar más resultados si el proveedor falló

    # INTEGRACION CONECTOR COMERCIAL (HOTMART MOCK)
    if state.get("use_commercial_connectors", False):
        market = state.get("market") or task.get("market")
        if not market:
            raise ValueError("HotMart connector requires 'market' field in state")
        else:
            from app.services.research.connector_registry import ConnectorRegistry
            
            connector_cls = ConnectorRegistry.get_connector_class("hotmart_mock")
            instance = connector_cls(config={"source_name": "hotmart_mock"})
            
            niche = state.get("target_segment") or None
            
            hotmart_results = await instance.discover_products(
                market=market,
                niche=niche,
                queries=task["queries"],
                max_results=min(state.get("max_results_per_query", 5), 10)
            )
            
            evidence.extend(hotmart_results)

    # Procesar resultados del proveedor principal (ya filtrados por except)
    for item in results:
        url = item.get("url") or ""
        title = str(item.get("title") or "").strip()
        observation = str(item.get("body") or "").strip()
        
        # Skip invalid items
        if not url or not title:
            continue  # Validar que title tenga contenido mínimo
        
        # Filtro único consistente: observation debe tener al menos 60 caracteres
        if len(observation) < 60:
            continue
        
        domain = urlparse(url).hostname or ""
        if not domain:
            continue
        
        normalized_url = url.lower().strip("/").split("?")[0]
        seen_urls = {ev["url"] for ev in evidence}
        if normalized_url in seen_urls:
            continue
        
        is_community = any(d in domain for d in COMMUNITY_DOMAINS)
        confidence = _confidence_level(
            is_community,
            item.get("score"),
            state.get("market"),
            state.get("target_segment"),
            f"{title} {observation}",
        )

        evidence.append({
            "area": area,
            "source": url,
            "url": url,
            "title": title,
            "observation": observation,
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "confidence": confidence,
            "geo_relevance": (
                "target_market"
                if _is_geo_relevant(f"{title} {observation}", geography)
                else None
            ),
            "source_type": (
                "demand_signal" if _is_demand_signal_url(url) else "web"
            ),
            "evidence_type": "search_result",
            "search_query": str(task["queries"]),
            "search_score": item.get("score"),
            "source_metadata": item.get("commercial"),
            "published_date": item.get("published_date"),
        })

    # Return evidence with consistent filtering (same threshold as above)
    return {"evidence": list(evidence),
            "errors": errors}
