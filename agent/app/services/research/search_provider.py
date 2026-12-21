"""Search provider configuration for Research Agent."""
import os
from pathlib import Path

from app.services.research.web_search_providers import (
    DEFAULT_MONTHLY_BUDGET,
    ExaSearchProvider,
    SearchBudget,
    TavilySearchProvider,
)


class ProviderError(Exception):
    """Error recuperable producido por un proveedor de búsqueda."""
    pass


def _env_flag(name, default="false"):
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def _env_int(name, default):
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def get_settings():
    """Obtener configuración de entorno con valores por defecto."""
    default_budget_file = str(
        Path(__file__).resolve().parents[3] / "data" / "search_budget.json"
    )
    return type('obj', (object,), {
        'TAVILY_API_KEY': os.getenv('TAVILY_API_KEY', ''),
        'EXA_API_KEY': os.getenv('EXA_API_KEY', ''),
        'TRAILSEARCH_SEARXNG_URL': os.getenv('TRAILSEARCH_SEARXNG_URL', 'http://localhost:8081'),
        # Opt-in flags: the default behaviour stays SearXNG-only (S2).
        'RESEARCH_USE_TAVILY': _env_flag('RESEARCH_USE_TAVILY'),
        'RESEARCH_USE_EXA': _env_flag('RESEARCH_USE_EXA'),
        'RESEARCH_TAVILY_MONTHLY_BUDGET': _env_int(
            'RESEARCH_TAVILY_MONTHLY_BUDGET', DEFAULT_MONTHLY_BUDGET
        ),
        'RESEARCH_EXA_MONTHLY_BUDGET': _env_int(
            'RESEARCH_EXA_MONTHLY_BUDGET', DEFAULT_MONTHLY_BUDGET
        ),
        'RESEARCH_SEARCH_BUDGET_FILE': os.getenv(
            'RESEARCH_SEARCH_BUDGET_FILE', default_budget_file
        ),
    })()


def get_search_provider():
    """Obtener el provider de búsqueda basado en preferencias y disponibilidad."""
    # Import the package module directly. A previous sys.path hack resolved a
    # stale duplicate at app/services/trailsearch_adapter.py instead of the
    # package module the tests cover, so production ran unfixed code.
    from app.services.research.trailsearch_adapter import get_trailsearch_adapter

    settings = get_settings()
    providers = []
    budget = SearchBudget(settings.RESEARCH_SEARCH_BUDGET_FILE)
    if settings.RESEARCH_USE_TAVILY and settings.TAVILY_API_KEY:
        providers.append(TavilySearchProvider(
            settings.TAVILY_API_KEY,
            budget,
            settings.RESEARCH_TAVILY_MONTHLY_BUDGET,
        ))
    if settings.RESEARCH_USE_EXA and settings.EXA_API_KEY:
        providers.append(ExaSearchProvider(
            settings.EXA_API_KEY,
            budget,
            settings.RESEARCH_EXA_MONTHLY_BUDGET,
        ))

    try:
        adapter = get_trailsearch_adapter(
            searxng_url=settings.TRAILSEARCH_SEARXNG_URL,
            web_providers=providers,
        )
        return adapter
    except Exception as e:
        print(f"ATTENTION Search provider initialization error: {type(e).__name__}: {str(e)[:100]}")
        raise