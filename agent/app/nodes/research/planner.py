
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
                "microemprendedores Argentina problemas administrar negocio",
                "emprendedores Argentina dificultades controlar ventas y gastos",
                "vendedores Instagram Argentina problemas gestionar pedidos",
                "pequeños negocios Argentina control de stock inventario",
                "emprendedores Argentina Excel planillas ventas administración",
                "site:reddit.com/r/NegociosArgentina emprendimiento problemas ventas",
                "site:reddit.com/r/Argentina emprendedores vender administrar negocio",
                "site:reddit.com/r/smallbusiness inventory sales tracking small business problems",
            ],
        },
    ]

    return {
        "research_plan": plan,
        "status": "researching",
    }
