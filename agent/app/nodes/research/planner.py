
from app.graph.research.state import ResearchState


# ---------------------------------------------------------------------------
# Niche discovery (T1 / S1, S3)
# ---------------------------------------------------------------------------
# Chosen niche-generation approach: a deterministic seed catalog of digital
# product niches plus search-based extraction. Rationale: app.services.llm_service
# is not wired into the research graph (only the legacy plan_node graph uses it),
# and its call_model blocks up to 120s against a remote Ollama host, raising
# ServiceUnavailableError when unreachable — not viable inside the deterministic
# planner/worker pipeline of the durable research graph. The catalog below is the
# agent's autonomous candidate generation (cap ~6-8): one job investigates every
# candidate niche across demand, competition/saturation, and commercial evidence
# (S3: no manual per-niche research). The use_data_connectors path is untouched:
# connectors run per worker task off the same state flags as market_validation.

NICHE_DISCOVERY_AREAS = ("demand", "competition", "commercial")

# Market conditioning (odd/tasks/research-pipeline-quality.md S1): a fixed,
# market-agnostic catalog made every niche_discovery job return the same
# generic niches (Canva templates, CVs, invoices) regardless of the request.
# The archetypes are therefore templated with the audience (first
# target-segment entry, falling back to the market) so the catalog never
# drifts from the niche under investigation. Deterministic: no LLM, no
# randomness, cap 6 (within the ~6-8 bound).
NICHE_ARCHETYPES = [
    {
        "niche": "plantillas de contenido digital para {audience}",
        "product": "Pack de 50 plantillas editables para {audience} del rubro {market}",
    },
    {
        "niche": "checklists y procesos operativos para {audience}",
        "product": "Pack de SOP y checklists operativos para {audience} del rubro {market}",
    },
    {
        "niche": "presupuestos y gestión de costos para {audience}",
        "product": "Plantilla de presupuesto y control de costos para {audience} del rubro {market}",
    },
    {
        "niche": "calendarios y planificación para {audience}",
        "product": "Calendario de 90 días y planificador para {audience} del rubro {market}",
    },
    {
        "niche": "guías y ebooks para {audience}",
        "product": "Ebook paso a paso para {audience} del rubro {market}",
    },
    {
        "niche": "herramientas de gestión y productividad para {audience}",
        "product": "Dashboard de gestión y ventas para {audience} del rubro {market}",
    },
]


def _niche_labels(market: str, segment: str | None) -> tuple[str, str]:
    """(audience, market) labels for niche conditioning. Audience comes from
    the first target-segment entry; falls back to the market when absent."""
    market_label = (market or "").strip().lower() or "emprendedores"
    audience = market_label
    if segment:
        first = segment.split("/")[0].strip().strip(".,;")
        if first:
            audience = first.lower()
    return audience, market_label


def _build_niche_catalog(market: str, segment: str | None) -> list[dict]:
    """Deterministic market-conditioned candidate niches (S1)."""
    audience, market_label = _niche_labels(market, segment)
    return [
        {
            "niche": archetype["niche"].format(audience=audience),
            "suggested_product": archetype["product"].format(
                audience=audience, market=market_label
            ),
        }
        for archetype in NICHE_ARCHETYPES
    ]


def _niche_area_queries(
    niche: str, area: str, market: str, geography: str, language_context: str
) -> list[str]:
    """Deterministic per-niche queries for one research dimension.

    demand: demand/trends intent. competition: saturation/seller-count and
    bestseller coverage. commercial: sales/price evidence on marketplaces
    (Gumroad included so connector-adjacent evidence still flows).
    """
    quoted = f'"{niche}"'
    if area == "demand":
        return [
            f'{quoted} demanda búsquedas tendencias compradores {geography} {language_context}',
            f'Google Trends {quoted} interés de búsqueda {geography}',
        ]
    if area == "competition":
        return [
            f'{quoted} competencia saturación cantidad de vendedores {geography}',
            f'{quoted} más vendidos best sellers marketplaces {geography}',
        ]
    # commercial: sales/prices (S1).
    return [
        f'site:gumroad.com {quoted} precio ventas {geography}',
        f'{quoted} "{market}" producto digital precio ventas comisiones {geography}',
        f'{quoted} ebook OR plantilla OR curso precio {geography}',
    ]


def _build_niche_discovery_plan(state: ResearchState) -> dict:
    """One job, zero manual per-niche research (S3): one task per
    (candidate niche x area) so each worker's evidence is attributable to a
    niche (the worker tags search_query = str(task["queries"]))."""
    market = state["market"]
    geography = state.get("geography") or "Argentina"
    language = state.get("language") or "es"
    language_context = "en español" if language.startswith("es") else "in English"

    catalog = _build_niche_catalog(market, state.get("target_segment"))
    plan = []
    for entry in catalog:
        niche = entry["niche"]
        for area in NICHE_DISCOVERY_AREAS:
            plan.append({
                "area": area,
                "niche": niche,
                "queries": _niche_area_queries(
                    niche, area, market, geography, language_context
                ),
            })

    return {
        "research_plan": plan,
        "status": "researching",
        "niche_catalog": catalog,
    }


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
    if (state.get("research_type") or "market_validation") == "niche_discovery":
        return _build_niche_discovery_plan(state)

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
                # Social tokens stripped (research-wave-2 T4): experiments
                # 2026-12-26 (docs/evaluations/PROBLEMS_AREA_EXPERIMENTS_2026-12-26.md)
                # showed twitter/instagram/facebook tokens attract social and
                # podcast noise (14 of 19 noise drops) without adding
                # indexability; the pain-point phrasing is what retains
                # evidence. Queries 2/3 differed only by token, so query 3
                # gains "clientes" to stay distinct.
                "emprendedor Argentina problemas negocio dificultades",
                "microemprendedor Argentina dificultad vender gestionar pedidos",
                "microemprendedor Argentina dificultad vender gestionar pedidos clientes",
                "emprendedor Argentina problema administrar negocio 2026",

                # Foros y comunidades locales
                "emprendedores.com foro problemas administrar negocio Argentina",
                "foros y comunidades de emprendedores Argentina problemas comunes 2026",

                # Búsqueda por pain points específicos (frases de dolor real)
                "\"no sé cómo\" vender online Argentina emprendedor",
                "\"dificultad para\" gestionar pedidos microemprendimiento",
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
