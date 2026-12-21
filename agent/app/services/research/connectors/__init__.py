"""Real-data connectors package (T1-T4 of real-data-connectors).

Providers return ResearchEvidence-aligned evidence dicts and never raise into
the research run; failures degrade to provenance-marked notes (S4).
"""
from app.services.research.connectors.base import (
    DEGRADED_DATA_MODE,
    EvidenceProvider,
    make_evidence,
    utc_now_iso,
)
from app.services.research.connectors.gumroad import GumroadProvider
from app.services.research.connectors.hn_algolia import HnAlgoliaProvider
from app.services.research.connectors.jina_reader import (
    JinaReaderProvider,
    get_jina_provider,
)
from app.services.research.connectors.page_enrichment import PageEnrichmentProvider
from app.services.research.connectors.reddit import RedditProvider, get_reddit_provider
from app.services.research.connectors.trends import (
    TrendsProvider,
    install_urllib3_retry_compat,
)
from app.services.research.connectors.wikipedia import WikipediaPageviewsProvider

__all__ = [
    "DEGRADED_DATA_MODE",
    "EvidenceProvider",
    "make_evidence",
    "utc_now_iso",
    "PageEnrichmentProvider",
    "GumroadProvider",
    "HnAlgoliaProvider",
    "JinaReaderProvider",
    "get_jina_provider",
    "RedditProvider",
    "get_reddit_provider",
    "TrendsProvider",
    "WikipediaPageviewsProvider",
    "install_urllib3_retry_compat",
]