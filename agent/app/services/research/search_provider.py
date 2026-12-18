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
    
    # Asegurar que app/services está en sys.path para importar trailsearch_adapter
    services_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    if services_dir not in sys.path:
        sys.path.insert(0, services_dir)
    
    # Ahora import TrailSearchAdapter
    from trailsearch_adapter import get_trailsearch_adapter
    
    try:
        adapter = get_trailsearch_adapter(
            searxng_url=get_settings().TRAILSEARCH_SEARXNG_URL
        )
        return adapter
    except Exception as e:
        print(f"ATTENTION Search provider initialization error: {type(e).__name__}: {str(e)[:100]}")
        raise

