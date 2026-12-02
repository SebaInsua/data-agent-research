
import re
import unicodedata
from functools import lru_cache
from datetime import datetime, timezone
from urllib.parse import urlparse

from app.graph.research.state import ResearchState
from app.services.research.search_provider import get_search_provider


_PROVIDER = get_search_provider()


# ---------------------------------------------------------------------
# CONSTANTS
# ---------------------------------------------------------------------

COMMUNITY_DOMAINS = (
    "reddit.com",
    "quora.com",
    "stackoverflow.com",
    "forosdelweb.com",
    "forobeta.com",
)

MARKETPLACE_DOMAINS = (
    "etsy.com",
    "gumroad.com",
    "hotmart.com",
    "mercadolibre.com",
)

COMMERCIAL_DOMAINS = (
    "shopify.com",
    "tiendanube.com",
    "empretienda.com",
    "pistacho.app",
    "pagy.shop",
)

OFFICIAL_SUFFIXES = (
    ".gob.ar",
    ".gov.ar",
    ".gov",
    ".edu.ar",
)

PROMOTIONAL_TERMS = (
    "contrata nuestros servicios",
    "nuestros servicios",
    "solicita una demo",
    "prueba gratis",
    "somos expertos",
    "agenda una consulta",
    "contactanos para",
    "conoce nuestros planes",
    "crea tu tienda",
    "empieza gratis",
    "comienza gratis",
)

EXPERIENCE_TERMS = (
    "me pasa",
    "me cuesta",
    "tengo problemas",
    "no puedo",
    "estoy buscando",
    "necesito",
    "me resulta dificil",
    "mi experiencia",
    "no funciona",
    "me gustaria",
    "alguien recomienda",
    "que herramienta usan",
    "que me recomiendan",
)

STATISTICAL_TERMS = (
    "segun el estudio",
    "segun el informe",
    "encuesta",
    "estadistica",
    "porcentaje",
    "tamaño de la muestra",
    "datos recopilados",
    "busquedas mensuales",
    "ventas mensuales",
    "resultados del estudio",
)

COMMERCIAL_TERMS = (
    "precio",
    "precios",
    "planes",
    "suscripcion",
    "comision",
    "tarifa",
    "costo mensual",
    "funcionalidades",
    "caracteristicas",
    "plan gratuito",
    "plan premium",
)

GENERIC_TERMS = (
    "ideas para emprender",
    "como empezar un negocio",
    "consejos para emprendedores",
    "guia para emprender",
    "negocios rentables",
    "oportunidades de negocio",
)

STOPWORDS = {
    "para", "como", "desde", "sobre", "entre", "hacia",
    "donde", "cuando", "porque", "esta", "este", "estos",
    "estas", "con", "sin", "por", "del", "las", "los",
    "una", "uno", "unos", "unas", "que", "sus", "mas",
    "the", "and", "for", "with", "from", "into",
    "your", "their", "how", "what",
}

AREA_TERMS = {
    "demand": (
        "demanda", "ventas", "vendidos", "compras",
        "consumidores", "busquedas", "tendencias",
        "conversion", "intencion de compra",
    ),
    "competitors": (
        "competidores", "alternativas", "precios",
        "planes", "funciones", "caracteristicas",
        "marketplace", "plataforma", "herramientas",
        "comparativa",
    ),
    "problems": (
        "problemas", "dificultades", "quejas",
        "frustraciones", "necesidades", "reclamos",
        "no puedo", "me cuesta", "necesito",
    ),
}

PROBLEM_TERMS = (
    "problema", "dificultad", "no puedo",
    "me cuesta", "necesito", "busco",
    "no encuentro", "me resulta dificil",
    "estoy buscando", "no funciona",
    "me gustaria", "falta de",
)

SEGMENT_TERMS = (
    "emprendedor", "emprendimiento",
    "negocio", "ventas", "clientes",
    "stock", "inventario", "pedidos",
    "productos", "servicios", "vender",
)


# ---------------------------------------------------------------------
# TEXT NORMALIZATION AND PATTERNS
# ---------------------------------------------------------------------

def normalize_text(value):
    value = str(value or "").lower()
    value = unicodedata.normalize("NFKD", value)

    return "".join(
        char for char in value
        if not unicodedata.combining(char)
    )


@lru_cache(maxsize=128)
def build_pattern(
    terms: tuple[str, ...],
    stem: bool = False,
):
    suffix = r"\w*" if stem else ""

    parts = [
        re.escape(normalize_text(term)) + suffix
        for term in terms
    ]

    return re.compile(
        r"\b(?:" + "|".join(parts) + r")\b"
    )


def domain_matches(
    domain: str,
    domains: tuple[str, ...],
) -> bool:
    domain = domain.lower().strip().removeprefix("www.")

    return any(
        f".{item}." in f".{domain}."
        for item in domains
    )


def contains_any(
    text: str,
    terms: tuple[str, ...],
) -> bool:
    normalized_text = normalize_text(text)

    return (
        build_pattern(terms, stem=True).search(normalized_text)
        is not None
    )


# Precompiled patterns
AREA_PATTERNS = {
    area: [
        build_pattern((term,), stem=True)
        for term in terms
    ]
    for area, terms in AREA_TERMS.items()
}

PROBLEM_PATTERN = build_pattern(PROBLEM_TERMS, stem=True)
SEGMENT_PATTERN = build_pattern(SEGMENT_TERMS, stem=True)

EXPERIENCE_PATTERN = build_pattern(EXPERIENCE_TERMS, stem=True)
STATISTICAL_PATTERN = build_pattern(STATISTICAL_TERMS, stem=True)
COMMERCIAL_PATTERN = build_pattern(COMMERCIAL_TERMS, stem=True)
GENERIC_PATTERN = build_pattern(GENERIC_TERMS, stem=True)


# ---------------------------------------------------------------------
# SOURCE CLASSIFICATION
# ---------------------------------------------------------------------

def classify_source_type(url, title, body):
    domain = (urlparse(url).hostname or "").lower()
    content = normalize_text(f"{title} {body}")

    if any(domain.endswith(suffix) for suffix in OFFICIAL_SUFFIXES):
        return "official_or_primary"

    if domain_matches(domain, COMMUNITY_DOMAINS):
        return "community"

    if domain_matches(domain, MARKETPLACE_DOMAINS):
        return "marketplace_or_competitor"

    if contains_any(content, PROMOTIONAL_TERMS):
        return "promotional_or_seo"

    if domain_matches(domain, COMMERCIAL_DOMAINS):
        return "commercial_provider"

    return "industry_or_research"


def classify_evidence_type(
    source_type: str,
    title: str,
    content: str,
) -> str:
    text = normalize_text(f"{title} {content}")

    if source_type in {
        "commercial_provider",
        "promotional_or_seo",
    }:
        return "commercial"

    if (
        source_type == "community"
        and EXPERIENCE_PATTERN.search(text)
        and SEGMENT_PATTERN.search(text)
    ):
        return "user_experience"

    if STATISTICAL_PATTERN.search(text):
        return "statistical"

    if source_type == "marketplace_or_competitor":
        return "commercial"

    informational_terms = (
        "guia", "consejos", "como empezar",
        "paso a paso", "herramientas recomendadas",
        "beneficios de",
    )

    if contains_any(text, informational_terms):
        return "informational"

    return "generic"


# ---------------------------------------------------------------------
# GEOGRAPHIC CLASSIFICATION
# ---------------------------------------------------------------------

def classify_geographic_relevance(url, title, body, geography):
    domain = (urlparse(url).hostname or "").lower()
    content = normalize_text(f"{title} {body}")
    target = normalize_text(geography).strip()

    if not target:
        return "unknown"

    explicit_context = re.search(
        rf"\b(en|para|mercado de|consumidores de)\s+"
        rf"{re.escape(target)}\b",
        content,
    )

    if explicit_context:
        return "target_market"

    if target == "argentina":
        if re.search(
            r"\b(ars|pesos argentinos|mercado argentino)\b",
            content,
        ):
            return "target_market"

        if domain.endswith(".ar") or re.search(
            r"\b(argentina|argentinos|argentinas)\b",
            content,
        ):
            return "argentina"

    regional_terms = (
        "chile", "chileno", "peru", "peruano",
        "uruguay", "uruguayo", "colombia",
        "colombiano", "mexico", "mexicano",
        "brasil", "brasileno", "latinoamerica", "latam",
    )

    if contains_any(content, regional_terms):
        return "regional"

    return "unknown"


# ---------------------------------------------------------------------
# RELEVANCE CALCULATION
# ---------------------------------------------------------------------

def calculate_relevance(title, body, query, area, evidence_type):
    title_text = normalize_text(title)
    content = normalize_text(f"{title} {body}")

    words = set(re.findall(r"\w+", content))
    title_words = set(re.findall(r"\w+", title_text))

    excluded_terms = {
        "problemas", "problema", "dificultades",
        "demanda", "precios", "competidores",
        "alternativas", "experiencias",
        "opiniones", "quejas", "busquedas",
    }

    query_terms = {
        term
        for term in re.findall(r"\w+", normalize_text(query))
        if len(term) > 3
        and term not in STOPWORDS
        and term not in excluded_terms
    }

    query_score = 0

    if query_terms:
        title_matches = len(query_terms.intersection(title_words))
        content_matches = len(query_terms.intersection(words))

        query_score = (
            (title_matches / len(query_terms)) * 2
            + (content_matches / len(query_terms)) * 2
        )

        if query_score < 1.0:
            return 0

    area_patterns = AREA_PATTERNS.get(area, [])

    area_matches = sum(
        1 for pattern in area_patterns
        if pattern.search(content)
    )

    area_score = min(3, area_matches * 0.75)

    score = query_score + area_score

    if evidence_type in ("statistical", "user_experience"):
        score += 1
    elif evidence_type == "commercial":
        score += 0.5
    elif evidence_type == "generic":
        score -= 1

    if area == "problems":
        has_problem = bool(PROBLEM_PATTERN.search(content))
        has_segment = bool(SEGMENT_PATTERN.search(content))

        if not has_problem:
            score -= 2

        if not has_segment:
            score -= 3

        if evidence_type != "user_experience":
            score -= 1

    return round(max(0, min(10, score)), 1)


# ---------------------------------------------------------------------
# RESEARCH WORKER
# ---------------------------------------------------------------------

def research_worker(state: ResearchState) -> dict:
    task = state["current_task"]
    area = task["area"]
    geography = state.get("geography")

    evidence = []
    errors = []
    seen_urls = set()
    domain_counts = {}

    discarded = {
        "missing_data": 0,
        "invalid_domain": 0,
        "duplicate_url": 0,
        "domain_limit": 0,
        "low_relevance": 0,
    }

    for query in task["queries"]:
        try:
            results = _PROVIDER.search(
                query,
                state.get("max_results_per_query", 5),
            )

            for item in results:
                try:
                    url = item.get("url") or ""
                    title = str(item.get("title") or "").strip()
                    observation = str(item.get("body") or "").strip()

                    if not url or not title or len(observation) < 100:
                        discarded["missing_data"] += 1
                        continue

                    parsed_url = urlparse(url)
                    domain = (parsed_url.hostname or "").lower()

                    if not domain:
                        discarded["invalid_domain"] += 1
                        continue

                    domain = domain.removeprefix("www.")

                    normalized_url = (
                        f"{parsed_url.scheme.lower()}://"
                        f"{domain}"
                        f"{parsed_url.path.rstrip('/')}"
                    )

                    if normalized_url in seen_urls:
                        discarded["duplicate_url"] += 1
                        continue

                    if domain_counts.get(domain, 0) >= 3:
                        discarded["domain_limit"] += 1
                        continue

                    source_type = classify_source_type(
                        url, title, observation
                    )

                    evidence_type = classify_evidence_type(
                        source_type, title, observation
                    )

                    relevance_score = calculate_relevance(
                        title,
                        observation,
                        query,
                        area,
                        evidence_type,
                    )

                    minimum_relevance = (
                        2.5 if area == "problems" else 3
                    )

                    if relevance_score < minimum_relevance:
                        discarded["low_relevance"] += 1
                        continue

                    geo_relevance = classify_geographic_relevance(
                        url, title, observation, geography
                    )

                    confidence = calculate_confidence(
                        source_type,
                        evidence_type,
                        relevance_score,
                        geo_relevance,
                    )

                    evidence.append({
                        "area": area,
                        "source": domain,
                        "url": url,
                        "title": title,
                        "observation": observation,
                        "search_query": query,
                        "search_score": item.get("score"),
                        "published_date": item.get("published_date"),
                        "favicon": item.get("favicon"),
                        "geo_relevance": geo_relevance,
                        "source_type": source_type,
                        "evidence_type": evidence_type,
                        "relevance_score": relevance_score,
                        "collected_at": datetime.now(
                            timezone.utc
                        ).isoformat(),
                        "confidence": confidence,
                    })

                    seen_urls.add(normalized_url)
                    domain_counts[domain] = (
                        domain_counts.get(domain, 0) + 1
                    )

                except Exception as exc:
                    errors.append(f"{area} - resultado: {exc}")

        except Exception as exc:
            errors.append(f"{area}: {exc}")

    return {
        "evidence": evidence,
        "errors": errors,
        "discarded": discarded,
    }


# ---------------------------------------------------------------------
# CONFIDENCE CALCULATION
# ---------------------------------------------------------------------

def calculate_confidence(
    source_type: str,
    evidence_type: str,
    relevance_score: float,
    geo_relevance: str,
) -> str:
    score = 0.0

    source_weights = {
        "official_or_primary": 0.35,
        "community": 0.30,
        "industry_or_research": 0.25,
        "marketplace_or_competitor": 0.20,
        "commercial_provider": 0.10,
        "promotional_or_seo": 0.05,
    }

    evidence_weights = {
        "user_experience": 0.30,
        "statistical": 0.30,
        "commercial": 0.15,
        "informational": 0.10,
        "generic": 0.05,
    }

    score += source_weights.get(source_type, 0.05)
    score += evidence_weights.get(evidence_type, 0.05)
    score += min(relevance_score / 10, 1) * 0.25

    if geo_relevance == "target_market":
        score += 0.10
    elif geo_relevance == "argentina":
        score += 0.05

    if relevance_score < 5:
        return "low"

    if score >= 0.70:
        return "high"

    if score >= 0.40:
        return "medium"

    return "low"
