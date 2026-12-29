import inspect
import logging
import re
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlparse
import asyncio

from app.graph.research.state import ResearchState
from app.services.research.url_dedup import normalized_url_key
from app.services.research.search_provider import ProviderError, get_search_provider
from app.services.research.trailsearch_adapter import TrailSearchProviderError
from app.services.research.connectors import (
    EtsyConnector,
    GumroadProvider,
    HnAlgoliaProvider,
    HotmartConnector,
    HotmartCategoriesProvider,
    ItchioConnector,
    PageEnrichmentProvider,
    PayhipConnector,
    TrendsProvider,
    WikipediaPageviewsProvider,
    get_reddit_provider,
)
from app.services.research.product_facts import enrich_product_facts


# Resuelto en el primer uso, no al importar: main.py carga agent/.env despues de
# importar el grafo de research (que importa este worker), asi que construir el
# provider al importar leeria un entorno vacio y desactivaria en silencio los
# flags opt-in de Tavily/Exa. _PROVIDER sigue siendo la global que los tests
# reemplazan; el getter la respeta y solo construye el provider si esta vacia.
_PROVIDER = None
_LOGGER = logging.getLogger(__name__)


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

# S2 (research-wave-1 T1): deterministic language check. Per-language function
# word vocabularies (accent-stripped, lowercase) used to detect EN/IT/Catalan
# contamination when a target language is set. Overlap across Romance languages
# is intentional: an item is only down-ranked when it shares NO token with the
# target vocabulary (conservative, lesson R3-001: never drop valid items).
LANGUAGE_VOCABULARIES = {
    "es": frozenset({
        "de", "del", "los", "las", "por", "para", "con", "que", "una", "como",
        "mas", "pero", "este", "esta", "todo", "todos", "toda", "sobre", "sin",
        "muy", "cuando", "donde", "tambien", "entre", "hasta", "desde", "solo",
        "puede", "mejor", "anos", "cada", "segun", "forma",
    }),
    "en": frozenset({
        "the", "and", "for", "with", "your", "from", "this", "that", "have",
        "has", "are", "was", "were", "will", "best", "top", "guide", "how",
        "what", "why", "you", "they", "them", "their", "there", "been",
        "does", "done", "make", "made", "most", "more", "than", "then",
        "where", "when", "which", "while", "about", "into", "over", "during",
        "before", "after", "above", "below",
    }),
    "it": frozenset({
        "della", "degli", "delle", "dello", "dalla", "dalle", "per", "con",
        "gli", "delle", "uno", "una", "come", "piu", "anche", "molto",
        "questo", "questa", "tutto", "tutta", "dove", "quando", "senza",
        "oltre", "nei", "negli", "nelle", "suo", "sua", "sono", "nel",
        "nella", "tra", "fra",
    }),
    "ca": frozenset({
        "els", "les", "del", "des", "per", "amb", "uns", "unes", "aquesta",
        "aqueix", "molt", "mes", "quan", "tot", "tota", "sense",
        "segon", "durant", "cada", "alts", "molts",
    }),
    "pt": frozenset({
        "dos", "das", "em", "nos", "nas", "com", "para", "pela", "pelo",
        "umas", "como", "mais", "muito", "este", "esta", "isso", "onde",
        "quando", "todos", "todas", "sem", "desde", "voce", "nao", "voce",
    }),
    "fr": frozenset({
        "des", "les", "pour", "avec", "sans", "sur", "sous", "qui", "est",
        "sont", "plus", "tres", "cette", "ces", "toutes", "quand",
        "comment", "dans", "son", "ses", "nos", "vos", "mes", "peut",
        "etre", "vous", "nous",
    }),
}


def _language_tokens(text: str) -> set:
    """Normalized tokens (accent-stripped, lowercase, length >= 2) of text."""
    normalized = unicodedata.normalize("NFD", (text or "").lower())
    without_marks = "".join(
        char for char in normalized if not unicodedata.combining(char)
    )
    return {
        token for token in re.split(r"[^a-z0-9]+", without_marks)
        if len(token) >= 2
    }


def text_matches_language(text: str, language) -> bool:
    """True when the text shares at least one token with the target language
    vocabulary (S2, research-wave-1 T1).

    Conservative by design: an unknown or absent language matches everything
    (never down-ranks), and only ZERO token overlap signals contamination.
    """
    vocab = LANGUAGE_VOCABULARIES.get((language or "").strip().lower())
    if not vocab:
        return True
    return bool(_language_tokens(text) & vocab)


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


# S2.4-geo (research-pipeline-strategies): regional terms per requested
# geography (accent-stripped, lowercase). Word-boundary matched like the
# geography name itself; a regional variant counts as geo-relevant (e.g.
# "Latinoamérica" evidence that only names Brasil/México is still in-region).
# Common Spanish/Portuguese country names of the region are accepted as
# variants of the regional geographies below.
_LATIN_AMERICA_REGION_TERMS = (
    # Regional geographies (LATAM and equivalents).
    "latam", "america latina", "latin america", "hispanoamerica",
    "iberoamerica",
    # Common Spanish/Portuguese country names of the region.
    "argentina", "brasil", "mexico", "colombia", "chile", "peru",
    "venezuela", "ecuador", "bolivia", "uruguay", "paraguay",
    "guatemala", "cuba", "panama", "costa rica", "honduras",
    "nicaragua", "el salvador",
)

GEOGRAPHY_REGIONAL_VARIANTS = {
    "latinoamerica": _LATIN_AMERICA_REGION_TERMS,
    "america latina": _LATIN_AMERICA_REGION_TERMS,
    "hispanoamerica": _LATIN_AMERICA_REGION_TERMS,
    "iberoamerica": _LATIN_AMERICA_REGION_TERMS,
    "latam": _LATIN_AMERICA_REGION_TERMS,
}


def _is_geo_relevant(text: str, geography: str | None) -> bool:
    """Return True when the target geography — or one of its regional variants
    (S2.4-geo) — is mentioned as a whole word in the evidence text.
    Word-boundary matching avoids tagging a larger word that merely contains
    the term as a substring (S4). Accent-stripping applies to both sides."""
    if not geography:
        return False
    haystack = _strip_accents(text)
    terms = [_strip_accents(geography)]
    terms.extend(GEOGRAPHY_REGIONAL_VARIANTS.get(
        _strip_accents(geography), ()
    ))
    return any(
        re.search(r"\b" + re.escape(term) + r"\b", haystack)
        for term in terms
    )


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
        get_reddit_provider(),  # disabled (empty) unless REDDIT_* creds are set
        # Wave 6 T4 (research-wave-6 S2): marketplace connectors. Hotmart/Etsy
        # are URL-seeded through SearXNG (no keyword search / captcha walls);
        # Payhip falls back to URL-seeding (discover 403); itch.io is
        # search-scrapeable. Plain classes, no credentials.
        HotmartConnector(),
        HotmartCategoriesProvider(),
        EtsyConnector(),
        PayhipConnector(),
        ItchioConnector(),
    )


def _normalized_url_key(url: str) -> str:
    """URL dedup key (S4, research-wave-1 T2).

    Delegates to the shared normalized key so the worker, the adapter and the
    graph-level merge_evidence collapse the same URLs: lowercase, scheme/www
    stripped, trailing slash, query string and fragment removed.
    """
    return normalized_url_key(url)


def _provider_supports_search_options(provider) -> bool:
    """True when the provider's search() accepts the SearXNG option kwargs
    (S2, research-wave-1 T1). Providers and test mocks that keep the old
    (query, max_results) contract are called without the options."""
    try:
        signature = inspect.signature(provider.search)
    except (TypeError, ValueError):
        return False
    return "language" in signature.parameters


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


async def research_worker(state: ResearchState) -> dict:
    """Execute research worker node, calling search provider asynchronously."""
    task = state["current_task"]
    area = task["area"]
    geography = state.get("geography")

    evidence = []
    errors = []

    provider = _resolve_provider()
    max_results = state.get("max_results_per_query", 5)
    try:
        # Execute async search against configured provider. S2 (research-wave-1
        # T1): SearXNG query options are wired from the research state; engines
        # stay driven by the container settings.yml (S3) and are not passed.
        if _provider_supports_search_options(provider):
            results = await provider.search(
                task["queries"],
                max_results,
                language=state.get("language") or "es",
                time_range="year",
                categories="general",
            )
        else:
            results = await provider.search(task["queries"], max_results)
        
    except (ProviderError, TrailSearchProviderError) as exc:
        # Error recuperable del proveedor - agregar a errors[]
        error_msg = str(exc)[:200]
        errors.append(error_msg)
        results = []  # No buscar más resultados si el proveedor falló

    language = state.get("language") or "es"

    # Observability (research-pipeline-strategies S2): per-path survivor
    # counts so a silent 0-contribution path (e.g. SearXNG returning nothing
    # with empty errors[]) is diagnosable from the logs.
    searxng_received = len(results)
    searxng_kept = 0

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
        
        # S4 (research-wave-1 T2): dedup on both sides with the shared
        # normalized key, so query/fragment variants collapse.
        normalized_url = normalized_url_key(url)
        seen_urls = {normalized_url_key(ev.get("url", "")) for ev in evidence}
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

        geo_relevance = (
            "target_market"
            if _is_geo_relevant(f"{title} {observation}", geography)
            else None
        )

        # S2 (research-wave-1 T1): deterministic down-rank, never a drop
        # (lesson R3-001). Language contamination and an unmentioned geography
        # both demote confidence to low; the item stays in the evidence.
        if not text_matches_language(f"{title} {observation}", language):
            confidence = "low"
        if geography and geo_relevance is None:
            confidence = "low"

        evidence.append({
            "area": area,
            "source": url,
            "url": url,
            "title": title,
            "observation": observation,
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "confidence": confidence,
            "geo_relevance": geo_relevance,
            "source_type": (
                "demand_signal" if _is_demand_signal_url(url) else "web"
            ),
            "evidence_type": "search_result",
            "search_query": str(task["queries"]),
            # S2.1 (research-pipeline-strategies): evidence is born tagged
            # with the niche that produced it, so ranking attributes without
            # guessing from query reprs.
            "niche_id": task.get("niche"),
            "search_score": item.get("score"),
            "source_metadata": item.get("commercial"),
            "published_date": item.get("published_date"),
        })
        searxng_kept += 1

    # INTEGRACION CONECTORES DE DATOS REALES (T4 / S4): additive evidence
    # collection. Gated behind 'use_data_connectors' so the existing
    # search-only behavior stays intact. Providers never raise; degraded
    # sources arrive as provenance-marked notes.
    connector_collected = 0
    connector_kept = 0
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
        connector_collected = len(connector_items)
        existing_keys = {_normalized_url_key(ev.get("url", "")) for ev in evidence}
        for item in connector_items:
            if item.get("evidence_type") == "enriched_page":
                # Merged into existing evidence; not appended, not tagged.
                _merge_enrichment(evidence, item)
                continue
            # S2.1 (research-pipeline-strategies): connector evidence is born
            # tagged in the worker loop (make_evidence accepts **extra; no
            # connector or base.py change needed).
            item["search_query"] = str(task["queries"])
            item["niche_id"] = task.get("niche")
            # S3 (research-followups): geo-tag connector evidence with the
            # same matcher (accent-stripped, word-boundary, regional variants)
            # and the same value shape as the SearXNG path above, so the
            # evaluator's geographic coverage counts connector evidence too.
            # Additive key; scoring is unchanged.
            item["geo_relevance"] = (
                "target_market"
                if _is_geo_relevant(
                    f"{item.get('title') or ''} {item.get('observation') or ''}",
                    geography,
                )
                else None
            )
            if item.get("data_mode") == "degraded":
                # degraded notes carry no URL and must stay visible as evidence
                evidence.append(item)
                connector_kept += 1
                continue
            key = _normalized_url_key(item.get("url", ""))
            if key and key not in existing_keys:
                evidence.append(item)
                existing_keys.add(key)
                connector_kept += 1

    # Wave 6 T3 (research-wave-6 S1): crawl marketplace product pages already
    # in the evidence and attach LLM-extracted facts (price/rating/sales).
    # Both flags default off, so the no-Strata regression stays untouched.
    enrich_product_facts(evidence, market=state.get("market"))

    # Observability (research-pipeline-strategies S2): one line per task with
    # survivor counts per path (searxng=kept/received, connector=kept/collected).
    _LOGGER.info(
        "research worker per-path survivors: area=%s niche=%s "
        "searxng=%d/%d connector=%d/%d errors=%d",
        area, task.get("niche"),
        searxng_kept, searxng_received,
        connector_kept, connector_collected, len(errors),
    )

    # Return evidence with consistent filtering (same threshold as above)
    return {"evidence": list(evidence),
            "errors": errors}
