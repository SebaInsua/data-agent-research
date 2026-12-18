
from app.graph.research.state import ResearchState


def build_research_plan(state: ResearchState) -> dict:
    market = state["market"]
    segment = state["target_segment"]
    geography = state.get("geography") or "Argentina"
    language = state.get("language") or "es"

    locale = f" en {geography}"
    language_context = (
        "en español" if language.startswith("es") else "in English"
    )

    plan = [
        {
            "area": "demand",
            "queries": [
                f'"{market}" demanda búsquedas tendencias consumidores{locale} {language_context}',
                f'"productos digitales" búsquedas mensuales intención de compra{locale}',
                f'"plantillas digitales" OR ebooks OR cursos online demanda{locale}',
                f"site:cace.org.ar comercio electrónico estadísticas consumidores{locale}",
                f"Google Trends productos digitales plantillas cursos búsquedas{locale}",
            ],
        },
        {
            "area": "competitors",
            "queries": [
                f'"{market}" plataformas competidores alternativas precios{locale}',
                f'"productos digitales" plataformas para vender comisiones planes{locale}',
                f'"plantillas para emprendedores" precios productos digitales{locale}',
                f"comparativa herramientas gestión ventas gastos stock microemprendimientos{locale}",
                f"marketplaces productos digitales Argentina vendedores ofertas",
            ],
        },
        {
            "area": "problems",
            "queries": [
                # Experimento #1: Fuentes alternativas a Reddit (más activo en 2026)
                "emprendedor Argentina problemas negocio dificultades twitter",
                "microemprendedor Argentina dificultad vender gestionar pedidos twitter",
                
                # Instagram (capturar posts públicos con problemas reportados)
                "microemprendedor Argentina dificultad vender gestionar pedidos instagram",
                "emprendedor Argentina problema administrar negocio 2026 instagram",
                
                # Foros y comunidades locales
                "emprendedores.com foro problemas administrar negocio Argentina",
                "facebook.com grupos emprendedores Argentina problemas comunes 2026",
                
                # Búsqueda por pain points específicos (frases de dolor real)
                "\"no sé cómo\" vender online Argentina emprendedor",
                "\"dificultad para\" gestionar pedidos Instagram microemprendimiento",
                "\"problema con\" cobrar clientes emprendimiento Argentina",
                
                # Reddit (mantener como backup - baja prioridad ahora)
                "site:reddit.com/r/NegociosArgentina emprendimiento problemas ventas",
            ],
        },
    ]

    return {
        "research_plan": plan,
        "status": "researching",
    }
