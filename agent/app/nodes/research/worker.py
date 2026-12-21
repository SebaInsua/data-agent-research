import re
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlparse
import asyncio

from app.graph.research.state import ResearchState
from app.services.research.search_provider import ProviderError, get_search_provider
from app.services.research.trailsearch_adapter import TrailSearchProviderError
from app.services.research.connectors import (
    GumroadProvider,
    HnAlgoliaProvider,
    PageEnrichmentProvider,
    TrendsProvider,
    WikipediaPageviewsProvider,
    get_jina_provider,
    get_reddit_provider,
)
try:
    from app.services.research.hotmart_mock import HotmartMockConnector
except ImportError:
    pass  # Conector no disponible, continuar sin él


# Resuelto en el primer uso, no al importar: main.py carga agent/.env despues de
# importar el grafo de research (que importa este worker), asi que construir el
# provider al importar leeria un entorno vacio y desactivaria en silencio los
# flags opt-in de Tavily/Exa. _PROVIDER sigue siendo la global que los tests
# reemplazan; el getter la respeta y solo construye el provider si esta vacia.
_PROVIDER = None


def _resolve_provider():
    global _PROVIDER
    if _PROVIDER is None:
        _PROVIDER = get_search_provider()
    return _PROVIDER

# Constants for source classification
COMMUNITY_DOMAINS = ("reddit.com", "twitter.com", "facebook.com", "linkedin.com")
# Social/profile/podcast domains that yield low-signal noise (a single post, a
# personal profile, or a podcast feed) instead of market evidence (S1). Matched
# as exact host or host suffix so a short entry like "x.com" never flags an
# unrelated host such as "fox.com".
SOCIAL_NOISE_DOMAINS = (
    "linkedin.com", "twitter.com", "x.com", "instagram.com",
    "facebook.com", "tiktok.com", "substack.com",
)
# Bestseller markers in path/query for demand-signal tagging (B2/S1), matched
# case/accent-insensitive via _strip_accents.
DEMAND_SIGNAL_MARKERS = (
    "best-sellers", "bestsellers", "mas-vendidos", "mas vendidos",
)
EXPERIENCE_PATTERN = re.compile(r"(?i)\b(experience|worked|employed|hired)\b.*?(resume|cv|portfolio)")
SEGMENT_PATTERN = re.compile(r"industry|market|company|platform|software|tool|service")
PROBLEM_PATTERN = re.compile(r"(?i)(problems|issues|challenges)\b")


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


def _is_noise_domain(domain: str) -> bool:
    """Return True for social/profile/podcast domains that yield low-signal
    noise (a single post, a personal profile, or a podcast feed) instead of
    market evidence (S1). Matched as exact host or host suffix so a short entry
    like "x.com" never flags an unrelated host such as "fox.com"."""
    d = (domain or "").lower()
    return any(d == bad or d.endswith("." + bad) for bad in SOCIAL_NOISE_DOMAINS)


def _is_geo_relevant(text: str, geography: str | None) -> bool:
    """Return True when the target geography is mentioned as a whole word in the
    evidence text. Word-boundary matching avoids tagging a larger word that
    merely contains the geography name as a substring (S4)."""
    if not geography:
        return False
    pattern = r"\b" + re.escape(_strip_accents(geography)) + r"\b"
    return re.search(pattern, _strip_accents(text)) is not None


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


def _connector_providers():
    """Real-data connectors for evidence collection (T4); monkeypatchable in tests."""
    return (
        TrendsProvider(),
        WikipediaPageviewsProvider(),
        PageEnrichmentProvider(),
        GumroadProvider(),
        HnAlgoliaProvider(),
        get_jina_provider(),  # disabled (empty) unless RESEARCH_USE_JINA is on
        get_reddit_provider(),  # disabled (empty) unless REDDIT_* creds are set
    )


def _normalized_url_key(url: str) -> str:
    """URL dedup key matching the graph-level merge_evidence convention."""
    return (url or "").lower().strip("/").split("?")[0]


def _merge_enrichment(evidence: list, enriched_item: dict) -> None:
    """Merge full-page enrichment into the matching search evidence, in place.

    Graph-level evidence merging dedupes by URL (first wins), so enriched
    evidence is merged into the existing record rather than appended as a
    duplicate. Missing commercial fields are filled from the full-page
    extraction; provenance is always recorded.
    """
    enriched_key = _normalized_url_key(enriched_item.get("url", ""))
    if not enriched_key:
        return
    metadata = enriched_item.get("source_metadata") or {}
    enrichment = metadata.get("enrichment") or {}
    provenance = metadata.get("provenance") or {}
    for item in evidence:
        if _normalized_url_key(item.get("url", "")) != enriched_key:
            continue
        merged = dict(item.get("source_metadata") or {})
        for field in ("marketplace", "price", "currency", "sales_count", "reviews_count"):
            if enrichment.get(field) is not None and merged.get(field) is None:
                merged[field] = enrichment[field]
        merged["enrichment"] = {
            "source": "enriched_page",
            "extracted": enrichment,
            "provenance": provenance,
        }
        item["source_metadata"] = merged
        return


def _merge_reader_extract(evidence: list, reader_item: dict, geography, market, target_segment) -> None:
    """Upgrade the matching search evidence with full-page reader text, in place.

    Evidence text is a ~150-char search snippet, so geographic tagging and
    market relevance both fail on thin text (documented as geographic coverage
    0/N). The full page text re-tags ``geo_relevance`` and recomputes
    ``confidence``. The snippet itself is kept: the aggregator dedupes on
    ``title|observation`` and the scorer detects audience channels from it.
    Every change here is monotonic; nothing drops or shortens evidence.
    """
    enriched_key = _normalized_url_key(reader_item.get("url", ""))
    if not enriched_key:
        return
    text = str(reader_item.get("observation") or "").strip()
    if not text:
        return
    metadata = reader_item.get("source_metadata") or {}
    provenance = metadata.get("provenance") or {}
    for item in evidence:
        if _normalized_url_key(item.get("url", "")) != enriched_key:
            continue
        full_text = f"{item.get('title') or ''} {item.get('observation') or ''} {text}"
        if item.get("geo_relevance") is None and _is_geo_relevant(full_text, geography):
            item["geo_relevance"] = "target_market"
        domain = urlparse(item.get("url") or "").hostname or ""
        is_community = any(d in domain for d in COMMUNITY_DOMAINS)
        item["confidence"] = _confidence_level(
            is_community,
            item.get("search_score"),
            market,
            target_segment,
            full_text,
        )
        merged = dict(item.get("source_metadata") or {})
        merged["reader"] = {"text": text, "provenance": provenance}
        item["source_metadata"] = merged
        return


async def research_worker(state: ResearchState) -> dict:
    """Execute research worker node, calling search provider asynchronously."""
    task = state["current_task"]
    area = task["area"]
    geography = state.get("geography")

    evidence = []
    errors = []

    try:
        # Execute async search against configured provider
        results = await _resolve_provider().search(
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

        # S1: drop social/profile/podcast noise before it becomes evidence.
        if _is_noise_domain(domain):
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

    # INTEGRACION CONECTORES DE DATOS REALES (T4 / S4): additive evidence
    # collection. Gated behind 'use_data_connectors' so the existing
    # search-only behavior stays intact. Providers never raise; degraded
    # sources arrive as provenance-marked notes.
    if state.get("use_data_connectors", False):
        market = state.get("market") or task.get("market")
        target_segment = state.get("target_segment")
        language = state.get("language", "es")
        connector_items = []
        for provider in _connector_providers():
            try:
                connector_items.extend(provider.collect(
                    area,
                    market=market,
                    target_segment=target_segment,
                    geography=geography,
                    language=language,
                    evidence=evidence,
                ))
            except Exception as exc:  # defensive; providers already swallow errors
                errors.append(
                    f"connector '{getattr(provider, 'name', '?')}' failed: "
                    f"{type(exc).__name__}: {str(exc)[:150]}"
                )
        existing_keys = {_normalized_url_key(ev.get("url", "")) for ev in evidence}
        for item in connector_items:
            if item.get("evidence_type") == "enriched_page":
                _merge_enrichment(evidence, item)
                continue
            if item.get("evidence_type") == "reader_extract":
                _merge_reader_extract(evidence, item, geography, market, target_segment)
                continue
            if item.get("data_mode") == "degraded":
                # degraded notes carry no URL and must stay visible as evidence
                evidence.append(item)
                continue
            key = _normalized_url_key(item.get("url", ""))
            if key and key not in existing_keys:
                evidence.append(item)
                existing_keys.add(key)

    # Return evidence with consistent filtering (same threshold as above)
    return {"evidence": list(evidence),
            "errors": errors}
