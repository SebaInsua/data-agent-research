"""Search provider configuration for Research Agent."""
import os
import sys


class ProviderError(Exception):
    """Error recuperable producido por un proveedor de búsqueda."""
    pass

def get_settings():
    """Obtener configuración de entorno con valores por defecto."""
    return type('obj', (object,), {
        'TAVILY_API_KEY': os.getenv('TAVILY_API_KEY', ''),
        'TRAILSEARCH_SEARXNG_URL': os.getenv('TRAILSEARCH_SEARXNG_URL', 'http://localhost:8081'),
    })()

def get_search_provider():
    """Obtener el provider de búsqueda basado en preferencias y disponibilidad."""
    # Import the package module directly. A previous sys.path hack resolved a
    # stale duplicate at app/services/trailsearch_adapter.py instead of the
    # package module the tests cover, so production ran unfixed code.
    from app.services.research.trailsearch_adapter import get_trailsearch_adapter
    
    try:
        adapter = get_trailsearch_adapter(
            searxng_url=get_settings().TRAILSEARCH_SEARXNG_URL
        )
        return adapter
    except Exception as e:
        print(f"ATTENTION Search provider initialization error: {type(e).__name__}: {str(e)[:100]}")
        raise

