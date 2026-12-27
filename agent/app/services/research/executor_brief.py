"""Executor handoff brief (Fase 4 / R2).

Turns a research report into a build-ready handoff for the executor agent that
implements the digital product. Two kinds of fields, kept strictly apart:

- **Measured** (``price_band``, ``competition``, ``demand_signals``): derived
  only from real collected evidence (e.g. the Gumroad connector). Each carries
  a ``provenance`` marker (``real`` / ``derived`` / ``unavailable``) and never
  invents numbers. Wave 2 T2 (S2): ``demand_signals`` provenance is honest per
  signal kind — snippet-based observations without measured numbers are
  ``derived``; only signals carrying measured numbers (Gumroad ratings) are
  ``real``, following the candidate_scoring honesty rule.
- **Advisory** (``differentiation``, ``mvp_scope``, ``success_criteria``):
  recommendations derived from the measured data, explicitly marked as such so
  they are never mistaken for measured data.
"""
from statistics import median

from app.nodes.research.candidate_scoring import (
    audience_channels,
    candidate_is_relevant,
    relevance_terms,
)

__all__ = ["build_executor_brief", "render_brief_markdown"]

# Wave 1 T4 (S1): escape-hatch warning (lesson R3-001) — when no candidate
# matches the relevance terms, the brief falls back to the unfiltered top and
# says so in its warnings.
RELEVANCE_FALLBACK_WARNING = (
    "ningún candidate coincidió con los términos de relevancia; "
    "fallback al top sin filtrar"
)


# ---------------------------------------------------------------------------
# Measured-field builders (real evidence only; provenance-marked)
# ---------------------------------------------------------------------------

def _pick_brief_candidate(report):
    """Top candidate for the brief, relevance-filtered (wave 1 T4 / S1).

    Filters the report's candidates with relevance_terms(market, target
    segment, objective) + candidate_is_relevant and returns the top among the
    relevant ones. The report's candidates list is never modified — the filter
    is brief-side only (ranking already filters internally). Returns
    (candidate, fell_back): when the filter empties the list, falls back to
    the unfiltered top with fell_back=True (R3-001: the filter always has an
    escape hatch). Empty terms keep every candidate; no candidates -> (None,
    False) with no warning.
    """
    candidates = report.get("candidates") or []
    if not candidates:
        return None, False
    terms = relevance_terms(
        report.get("market"), report.get("target_segment"), report.get("objective")
    )
    relevant = [
        candidate for candidate in candidates
        if candidate_is_relevant(candidate, terms)
    ]
    if relevant:
        return relevant[0], False
    return candidates[0], True


def _collect_gumroad_prices(evidence):
    """Real measured prices from Gumroad connector evidence."""
    prices, currencies = [], []
    for item in evidence:
        if item.get("source_type") != "gumroad":
            continue
        product = (item.get("source_metadata") or {}).get("product") or {}
        price = product.get("price")
        if isinstance(price, (int, float)):
            prices.append(float(price))
            if product.get("currency"):
                currencies.append(str(product["currency"]))
    return prices, currencies


def _build_price_band(evidence, candidates):
    prices, currencies = _collect_gumroad_prices(evidence)
    # Wave 6 T5 (research-wave-6 S1): prices extracted from product pages by
    # the local LLM are observed facts too — they join the measured pool.
    for item in evidence:
        facts = item.get("facts")
        if isinstance(facts, dict):
            price = facts.get("price")
            if isinstance(price, (int, float)) and not isinstance(price, bool):
                prices.append(float(price))
                if facts.get("currency"):
                    currencies.append(str(facts["currency"]))
    if prices:
        currency = max(set(currencies), key=currencies.count) if currencies else None
        return {
            "min": min(prices),
            "median": round(median(prices), 2),
            "max": max(prices),
            "currency": currency,
            "sample_count": len(prices),
            "provenance": "real",
        }
    # Fallback: candidate prices (derived from evidence, not directly measured).
    candidate_prices = [
        float(c["price"]) for c in candidates
        if isinstance(c.get("price"), (int, float))
    ]
    if candidate_prices:
        return {
            "min": min(candidate_prices),
            "median": round(median(candidate_prices), 2),
            "max": max(candidate_prices),
            "currency": candidates[0].get("currency"),
            "sample_count": len(candidate_prices),
            "provenance": "derived",
        }
    return {
        "min": None, "median": None, "max": None,
        "currency": None, "sample_count": 0, "provenance": "unavailable",
    }


def _observed_facts(evidence):
    """Aggregate the numeric facts attached to evidence by the wave 6 crawl.

    Returns rating_average / reviews_count / sales_count (max observed, when
    several items carry facts) plus a provenance marker: "extracted" when at
    least one numeric fact exists, "unavailable" otherwise. Facts come from
    the local LLM reading product pages, so they are observed but not
    marketplace-native numbers.
    """
    ratings, reviews, sales = [], [], []
    for item in evidence:
        facts = item.get("facts")
        if not isinstance(facts, dict):
            continue
        for bucket, key in ((ratings, "rating"), (reviews, "reviews_count"),
                            (sales, "sales_count")):
            value = facts.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                bucket.append(float(value))
    return {
        "rating_average": round(max(ratings), 2) if ratings else None,
        "reviews_count": int(max(reviews)) if reviews else None,
        "sales_count": int(max(sales)) if sales else None,
        "provenance": (
            "extracted" if (ratings or reviews or sales) else "unavailable"
        ),
    }


def _saturation_level(gumroad_products):
    if gumroad_products is None:
        return None
    if gumroad_products < 5:
        return "low"
    if gumroad_products <= 15:
        return "medium"
    return "high"


def _build_competition(evidence, candidates):
    gumroad_totals = []
    for item in evidence:
        if item.get("source_type") != "gumroad":
            continue
        total = (item.get("source_metadata") or {}).get("marketplace_total")
        if isinstance(total, int):
            gumroad_totals.append(total)
    gumroad_products = max(gumroad_totals) if gumroad_totals else None
    return {
        "gumroad_products": gumroad_products,
        "saturation_level": _saturation_level(gumroad_products),
        "candidate_count": len(candidates),
        "provenance": "real" if gumroad_products is not None else "unavailable",
    }


def _build_demand_signals(evidence):
    """Demand signals from evidence, with measured-number awareness.

    Wave 2 T2 (S2): snippet-based `demand_signal` observations carry no
    measured numbers and are derived, never "real". Gumroad rating signals
    carry measured numbers (rating_average / rating_count). Returns
    (signals, has_measured_numbers) so the brief's provenance marker stays
    honest (candidate_scoring honesty rule, S5).
    """
    signals = []
    has_measured_numbers = False
    for item in evidence:
        source_type = item.get("source_type")
        if source_type == "demand_signal":
            observation = (item.get("observation") or "").strip()
            if observation:
                # Snippet-based signal: no measured numbers -> derived.
                signals.append(observation)
        elif source_type == "gumroad":
            product = (item.get("source_metadata") or {}).get("product") or {}
            average = product.get("rating_average")
            if average is not None:
                # Measured number observed -> genuine "real" signal.
                has_measured_numbers = True
                signals.append(
                    f"Gumroad '{product.get('name')}': "
                    f"rating {average}/5 ({product.get('rating_count')} reviews)"
                )
    return signals, has_measured_numbers


# ---------------------------------------------------------------------------
# Advisory builders (recommendations, clearly not measured data)
# ---------------------------------------------------------------------------

def _derive_product_type(target_segment, objective):
    text = f"{target_segment} {objective}".lower()
    hints = {
        "curso": "course", "cursos": "course", "course": "course",
        "ebook": "ebook", "e-book": "ebook", "libro": "ebook", "guía": "ebook",
        "plantilla": "template", "template": "template", "excel": "template",
        "presets": "preset", "preset": "preset",
        "calculadora": "tool", "herramienta": "tool", "tool": "tool", "app": "tool",
    }
    for key, value in hints.items():
        if key in text:
            return value
    return "digital_product"


def _advisory_differentiation(price_band, competition):
    angles = []
    if competition.get("gumroad_products") is not None and competition["gumroad_products"] < 5:
        angles.append(
            "Pocos competidores directos en Gumroad: posicionarse rápido como referencia del nicho."
        )
    if price_band.get("provenance") == "real":
        angles.append(
            f"Banda de precio real {price_band['min']}–{price_band['max']} "
            f"{price_band['currency'] or ''}: diferenciar por profundidad y actualización, no por precio bajo."
        )
    angles.append(
        "Diferenciarse por calidad, actualización y soporte; el precio bajo no es ventaja sostenible."
    )
    return angles


def _advisory_mvp_scope(concept):
    return {
        "format": concept.get("product_type") or "digital_product",
        "first_version": (
            "MVP mínimo viable: resolver el problema central del nicho con el menor "
            "alcance que ya permita vender."
        ),
        "notes": "Recortar alcance antes de pulir; validar con pocas ventas reales.",
    }


def _advisory_success_criteria():
    return [
        "Primeras ventas reales en el marketplace objetivo.",
        "Feedback de usuarios iniciales: ¿resuelve el problema del nicho?",
        "Tasa de conversión de la página de venta.",
    ]


def _build_audience_channel(evidence):
    """Advisory audience/channel section (Fase 5 / T1, R6 / S3).

    Derived from a keyword scan over the collected evidence (title +
    observation + url); provenance "derived", never measured data.
    """
    result = audience_channels(evidence)
    return {
        "channels": result["channels"],
        "total_mentions": result["total_mentions"],
        "top_channels": [c["name"] for c in result["channels"]][:3],
        "provenance": result["provenance"],
        "advisory": (
            "Canales de distribución sugeridos por keywords en la evidencia "
            "recolectada; derivado, no medido."
        ),
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def build_executor_brief(report, niche_ranking=None) -> dict:
    """Derive a build-ready executor brief from a research report.

    The concept candidate is relevance-filtered (wave 1 T4 / S1): the top
    RELEVANT candidate wins; when none matches, the unfiltered top is used
    with a warning (R3-001 escape hatch). The report's candidates list is
    never modified.

    niche_ranking (wave 1 T4 / S1, optional): when non-empty (niche_discovery
    with ranked niches), the brief's concept/audience are seeded from the
    rank-1 entry (niche name, suggested product, price band from its
    attributed evidence) instead of the raw top candidate. Other brief fields
    keep their current sources.
    """
    report = report or {}
    candidates = report.get("candidates") or []
    evidence = report.get("evidence") or []
    target_segment = report.get("target_segment") or ""
    objective = report.get("objective") or ""
    top, relevance_fallback = _pick_brief_candidate(report)

    price_band = _build_price_band(evidence, candidates)
    competition = _build_competition(evidence, candidates)
    demand_signals, demand_signals_measured = _build_demand_signals(evidence)
    audience_channel = _build_audience_channel(evidence)
    observed_facts = _observed_facts(evidence)

    # Wave 2 T2 (S2): honest provenance for the demand signals — "real" only
    # when measured numbers exist (candidate_scoring.demand_signals() same
    # convention: observed numbers drive "real"); snippet-based lists are
    # "derived"; empty stays "unavailable".
    if demand_signals_measured:
        demand_signals_provenance = "real"
    elif demand_signals:
        demand_signals_provenance = "derived"
    else:
        demand_signals_provenance = "unavailable"

    rank1 = None
    if niche_ranking:
        first = niche_ranking[0]
        rank1 = first if isinstance(first, dict) else None

    if rank1 is not None:
        concept = {
            "title_stem": (
                rank1.get("suggested_product")
                or (top or {}).get("title_stem")
                or ""
            ),
            "marketplace": (top or {}).get("marketplace") or "",
            "niche": rank1.get("niche") or "",
            "product_type": _derive_product_type(target_segment, objective),
        }
        audience = rank1.get("niche") or ""
        # Price band from the rank-1 entry's attributed-evidence price (its
        # best relevant candidate); provenance "derived" — no direct Gumroad
        # measurement here, nothing fabricated. Without a price the measured
        # band stands.
        if rank1.get("price") is not None:
            price_band = {
                "min": rank1["price"],
                "median": rank1["price"],
                "max": rank1["price"],
                "currency": rank1.get("currency"),
                "sample_count": 1,
                "provenance": "derived",
            }
    else:
        concept = {
            "title_stem": (top or {}).get("title_stem") or "",
            "marketplace": (top or {}).get("marketplace") or "",
            "niche": target_segment,
            "product_type": _derive_product_type(target_segment, objective),
        }
        audience = target_segment

    warnings = list(report.get("limitations") or [])
    if relevance_fallback:
        warnings.append(RELEVANCE_FALLBACK_WARNING)

    return {
        "concept": concept,
        "audience": audience,
        "objective": objective,
        "sellability": (top or {}).get("sellability"),
        "price_band": price_band,
        "competition": competition,
        "demand_signals": demand_signals,
        "observed_facts": observed_facts,
        "audience_channel": audience_channel,
        "differentiation": _advisory_differentiation(price_band, competition),
        "mvp_scope": _advisory_mvp_scope(concept),
        "success_criteria": _advisory_success_criteria(),
        "provenance": {
            "measured": {
                "price_band": price_band["provenance"],
                "competition": competition["provenance"],
                "demand_signals": demand_signals_provenance,
                "observed_facts": observed_facts["provenance"],
            },
            "advisory_note": (
                "Los campos 'differentiation', 'mvp_scope', 'success_criteria' y "
                "'audience_channel' son recomendaciones advisory derivadas de los "
                "datos medidos; no son datos medidos."
            ),
        },
        "warnings": warnings,
    }


def render_brief_markdown(brief) -> str:
    """Render the brief as markdown the executor agent can read."""
    brief = brief or {}
    concept = brief.get("concept") or {}
    lines = [f"# Brief para ejecutor: {concept.get('niche') or 'nicho'}", ""]
    lines.append(
        f"**Producto:** {concept.get('title_stem') or '(sin título)'} · "
        f"formato sugerido: {concept.get('product_type')}"
    )
    lines.append(f"**Audiencia:** {brief.get('audience') or 'n/d'}")
    lines.append(f"**Marketplace:** {concept.get('marketplace') or 'n/d'}")
    if brief.get("sellability") is not None:
        lines.append(f"**Sellability:** {brief['sellability']}/10")
    lines.append("")

    band = brief.get("price_band") or {}
    if band.get("provenance") == "unavailable":
        lines.append("**Banda de precio:** no disponible (sin datos reales medidos).")
    else:
        lines.append(
            f"**Banda de precio ({band.get('provenance')}):** {band.get('min')}–{band.get('max')} "
            f"{band.get('currency') or ''} (mediana {band.get('median')}, "
            f"{band.get('sample_count')} muestras)."
        )

    comp = brief.get("competition") or {}
    if comp.get("gumroad_products") is not None:
        lines.append(
            f"**Competencia:** {comp['gumroad_products']} productos en Gumroad "
            f"(saturación {comp.get('saturation_level')})."
        )
    else:
        lines.append("**Competencia:** no medida.")

    if brief.get("demand_signals"):
        signals_provenance = (
            (brief.get("provenance") or {}).get("measured", {})
        ).get("demand_signals")
        lines.append(f"**Señales de demanda ({signals_provenance}):**")
        for signal in brief["demand_signals"]:
            lines.append(f"- {signal}")

    audience = brief.get("audience_channel") or {}
    if audience.get("channels"):
        channel_names = ", ".join(
            f"{c['name']} ({c['mentions']})" for c in audience["channels"]
        )
        lines.append(
            f"**Canales de audiencia (advisory, derivado):** {channel_names}"
        )
    else:
        lines.append(
            "**Canales de audiencia:** sin señales en la evidencia recolectada."
        )

    lines.append("")
    lines.append("## Recomendaciones (advisory, no medidas)")
    for angle in brief.get("differentiation") or []:
        lines.append(f"- Diferenciación: {angle}")
    mvp = brief.get("mvp_scope") or {}
    if mvp:
        lines.append(f"- MVP: {mvp.get('first_version')}")
    for criterion in brief.get("success_criteria") or []:
        lines.append(f"- Éxito: {criterion}")

    lines.append("")
    note = (brief.get("provenance") or {}).get("advisory_note")
    if note:
        lines.append(f"> {note}")
    return "\n".join(lines)