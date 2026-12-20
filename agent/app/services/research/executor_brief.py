"""Executor handoff brief (Fase 4 / R2).

Turns a research report into a build-ready handoff for the executor agent that
implements the digital product. Two kinds of fields, kept strictly apart:

- **Measured** (``price_band``, ``competition``, ``demand_signals``): derived
  only from real collected evidence (e.g. the Gumroad connector). Each carries
  a ``provenance`` marker (``real`` / ``derived`` / ``unavailable``) and never
  invents numbers.
- **Advisory** (``differentiation``, ``mvp_scope``, ``success_criteria``):
  recommendations derived from the measured data, explicitly marked as such so
  they are never mistaken for measured data.
"""
from statistics import median

from app.nodes.research.candidate_scoring import audience_channels

__all__ = ["build_executor_brief", "render_brief_markdown"]


# ---------------------------------------------------------------------------
# Measured-field builders (real evidence only; provenance-marked)
# ---------------------------------------------------------------------------

def _top_candidate(report):
    candidates = report.get("candidates") or []
    return candidates[0] if candidates else None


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
    signals = []
    for item in evidence:
        source_type = item.get("source_type")
        if source_type == "demand_signal":
            observation = (item.get("observation") or "").strip()
            if observation:
                signals.append(observation)
        elif source_type == "gumroad":
            product = (item.get("source_metadata") or {}).get("product") or {}
            average = product.get("rating_average")
            if average is not None:
                signals.append(
                    f"Gumroad '{product.get('name')}': "
                    f"rating {average}/5 ({product.get('rating_count')} reviews)"
                )
    return signals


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

def build_executor_brief(report) -> dict:
    """Derive a build-ready executor brief from a research report."""
    report = report or {}
    candidates = report.get("candidates") or []
    evidence = report.get("evidence") or []
    target_segment = report.get("target_segment") or ""
    objective = report.get("objective") or ""
    top = _top_candidate(report)

    price_band = _build_price_band(evidence, candidates)
    competition = _build_competition(evidence, candidates)
    demand_signals = _build_demand_signals(evidence)
    audience_channel = _build_audience_channel(evidence)

    concept = {
        "title_stem": (top or {}).get("title_stem") or "",
        "marketplace": (top or {}).get("marketplace") or "",
        "niche": target_segment,
        "product_type": _derive_product_type(target_segment, objective),
    }

    return {
        "concept": concept,
        "audience": target_segment,
        "objective": objective,
        "sellability": (top or {}).get("sellability"),
        "price_band": price_band,
        "competition": competition,
        "demand_signals": demand_signals,
        "audience_channel": audience_channel,
        "differentiation": _advisory_differentiation(price_band, competition),
        "mvp_scope": _advisory_mvp_scope(concept),
        "success_criteria": _advisory_success_criteria(),
        "provenance": {
            "measured": {
                "price_band": price_band["provenance"],
                "competition": competition["provenance"],
                "demand_signals": "real" if demand_signals else "unavailable",
            },
            "advisory_note": (
                "Los campos 'differentiation', 'mvp_scope', 'success_criteria' y "
                "'audience_channel' son recomendaciones advisory derivadas de los "
                "datos medidos; no son datos medidos."
            ),
        },
        "warnings": list(report.get("limitations") or []),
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
        lines.append("**Señales de demanda:**")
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