
from app.graph.research.state import ResearchState


def _build_variations(area: str, market: str, segment: str | None, geography: str) -> list[str]:
    """Deterministic query variations so one research run does not rely on a
    single phrasing (spec S2/B9). At most 2 per area, appended after the
    existing fixed queries. No randomness."""
    if area == "demand":
        return [
            f'"digital products" demand trends buyers {market} {geography}',
            f'"{market}" precio cuánto cuesta ofertas {geography}',
        ]
    if area == "competitors":
        return [
            f'site:gumroad.com OR site:etsy.com OR site:hotmart.com "{market}" precio comisiones {geography}',
            f'"digital products" comparison alternatives best platforms for selling {market} {geography}',
        ]
    if area == "problems":
        english_pain_point = f"entrepreneur problems selling online {geography}"
        if segment:
            return [
                english_pain_point,
                f'"{segment}" problems challenges struggles selling {geography}',
            ]
        return [
            english_pain_point,
            f'"{market}" seller problems challenges struggles {geography}',
        ]
    return []


def _build_demand_signal_queries(market: str, geography: str) -> list[str]:
    """Deterministic demand-signal queries (B2/S1): one Google Trends-oriented
    and one marketplace bestseller-oriented. Demand area only, appended after
    the existing fixed queries and variations (max +2). No randomness."""
    return [
        f'tendencias de búsqueda "{market}" site:trends.google.com {geography}',
        f'"{market}" más vendidos best sellers {geography}',
    ]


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
                f'"{market}" "productos digitales" búsquedas mensuales intención de compra{locale}',
                f'"{market}" "plantillas digitales" OR ebooks OR cursos online demanda{locale}',
                f'site:cace.org.ar "{market}" comercio electrónico estadísticas consumidores{locale}',
                f'Google Trends "{market}" búsquedas tendencias{locale}',
            ],
        },
        {
            "area": "competitors",
            "queries": [
                f'"{market}" plataformas competidores alternativas precios{locale}',
                f'"{market}" "productos digitales" plataformas para vender comisiones planes{locale}',
                f'"{market}" "plantillas para emprendedores" precios productos digitales{locale}',
                f'"{market}" comparativa herramientas gestión ventas gastos stock microemprendimientos{locale}',
                f'"{market}" marketplaces productos digitales Argentina vendedores ofertas',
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

    # Append deterministic per-area variations after the fixed queries, keeping
    # the original queries' exact text and order.
    segment = state.get("target_segment")
    for task in plan:
        task["queries"] = list(task["queries"]) + _build_variations(
            task["area"], market, segment, geography
        )

    # B2: independent demand signals for the demand area only (additive, +2).
    for task in plan:
        if task["area"] == "demand":
            task["queries"] = list(task["queries"]) + _build_demand_signal_queries(
                market, geography
            )

    if state.get("prior_research"):
        # Continuation: deepen the prior research by validating real commercial
        # demand and competition for the same market/segment instead of broad
        # discovery. Evidence still lands in the scored demand area.
        validation_queries = [
            f'"{market}" validación demanda comercial precio intención de compra{locale} {language_context}',
            f'"{segment}" evidencia demanda real ventas facturación{locale} {language_context}',
            f'"{market}" competencia precios planes suscriptores comparación{locale} {language_context}',
        ]
        for task in plan:
            if task["area"] == "demand":
                task["queries"] = list(task["queries"]) + validation_queries

    return {
        "research_plan": plan,
        "status": "researching",
    }
