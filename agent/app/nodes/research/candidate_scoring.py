"""Sellability scoring (B3 / S1) and competition/saturation metric (B4 / S2).

Deterministic: no randomness, no time. Candidates are derived from evidence
items whose `source_metadata.commercial.marketplace` is not None, grouped by
(marketplace, title stem = first 40 normalized chars of the title).

Composite sellability score (B3): demand × competition × margin × creation
effort × platform legality, scaled 0-10.

NOTE on "creation effort": the B3 composite names creation effort as a
component, but no data source measuring creation effort exists yet. Effort is
therefore folded into the demand and margin proxies (sales/reviews counts and
price): a product that sells well at a given price already reflects the effort
market participants were willing to invest. When a real effort data source
becomes available, it should be added as its own component rather than kept
inside these proxies.

Saturation (B4): competition_index counts distinct commercial evidence URLs;
levels are low (<5), medium (5-15), high (>15). Cross-marketplace duplicates
per title stem (duplicates_by_stem) are the quality-of-saturation signal: the
same product sold in several places means the opportunity is already taken.
Observed marketplace breadth (S3/B4, additive): when the Gumroad connector
reports `source_metadata.marketplace_total` (real product count for the query),
the competition factor is penalized by that observed number (provenance
"real"); without it the derived URL/duplicate heuristic stands alone.

Demand signals (S2/B2, additive, provenance-aware per S5): Google Trends
interest index and Wikipedia pageviews reach the demand component ONLY when
real numbers are observed (Trends `interest_summary.average`, Wikipedia
`total_views`). Blocked/degraded sources (Trends 400, Wikipedia 404/403 in
this environment) mark the component "degraded" and contribute no fabricated
value; worker-tagged `demand_signal` search items carry no numbers and never
fabricate one.
"""
import unicodedata

# Canonical marketplace names produced by commercial extraction.
KNOWN_MARKETPLACES = frozenset({
    "Gumroad", "Etsy", "Hotmart", "MercadoLibre", "AppSumo",
    "eBay", "Amazon", "Shopify", "Kiwify", "Payhip",
})

TITLE_STEM_LENGTH = 40

# Demand/margin normalization constants (documented formula, B3).
DEMAND_SALES_CAP = 500
DEMAND_REVIEWS_CAP = 2000
MARGIN_PRICE_CAP = 50

# Demand-signal normalization constants (S2/B2): Trends interest is a 0-100
# index; Wikipedia pageviews are normalized against this documented cap.
DEMAND_PAGEVIEWS_CAP = 10000

# Observed marketplace breadth (S3/B4): Gumroad `marketplace_total` is
# normalized against this documented cap so more listed products saturate the
# competition factor more (total == cap -> 0.5 penalty; total 0 -> none).
MARKETPLACE_TOTAL_CAP = 200

# Connector source types whose numbers are real demand signals (S2/B2).
DEMAND_SIGNAL_SOURCE_TYPES = frozenset({"trend_signal", "pageviews"})

UNKNOWN_MARKETPLACE_LEGALITY = 0.4
UNKNOWN_PRICE_MARGIN = 0.5


def _commercial_of(item):
    """Return the commercial dict of an evidence item, or None.

    Canonical shape: `source_metadata.commercial`. Also accepts a
    `source_metadata` that is itself the commercial dict (has a "marketplace"
    key), which the worker currently stores directly.
    """
    metadata = item.get("source_metadata")
    if not isinstance(metadata, dict):
        return None
    nested = metadata.get("commercial")
    if isinstance(nested, dict):
        return nested
    if "marketplace" in metadata:
        return metadata
    return None


def _title_stem(title):
    """First 40 normalized chars: lowercase, NFD, accents/punctuation
    stripped, whitespace collapsed."""
    decomposed = unicodedata.normalize("NFD", (title or "").lower())
    without_marks = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    without_punctuation = "".join(
        char for char in without_marks if char.isalnum() or char.isspace()
    )
    collapsed = " ".join(without_punctuation.split())
    return collapsed[:TITLE_STEM_LENGTH]


def _origin_of(item):
    """Provenance origin of an evidence item's numbers (R5).

    'real' when contributed by a live connector (Gumroad discover), 'derived'
    for heuristic snippet extraction. Separates observed fact from inference.
    """
    if item.get("source_type") == "gumroad":
        return "real"
    return "derived"


def _observed_nonneg_int(value):
    """Return value when it is an observed non-negative int (bool excluded)."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _demand_signal_value(item):
    """Extract a 0-1 demand value from real observed numbers (S2/B2).

    Google Trends connector evidence: `source_metadata.interest_summary`
    average (0-100 index, normalized /100). Wikipedia connector evidence:
    `source_metadata.total_views` (normalized against DEMAND_PAGEVIEWS_CAP).
    Only connector source types count; anything else returns None so no value
    is ever fabricated (S5).
    """
    if item.get("source_type") not in DEMAND_SIGNAL_SOURCE_TYPES:
        return None
    metadata = item.get("source_metadata")
    if not isinstance(metadata, dict):
        return None
    summary = metadata.get("interest_summary")
    if isinstance(summary, dict):
        average = summary.get("average")
        if isinstance(average, (int, float)) and not isinstance(average, bool):
            return max(0.0, min(1.0, float(average) / 100.0))
    total_views = _observed_nonneg_int(metadata.get("total_views"))
    if total_views is not None:
        return min(1.0, total_views / DEMAND_PAGEVIEWS_CAP)
    return None


def demand_signals(evidence):
    """Observed demand-signal measurement (S2/B2), provenance-honest (S5).

    Real numbers only when observed: Trends interest averages and Wikipedia
    total pageviews. The strongest observed value drives `value`. Degraded
    connector notes (data_mode == "degraded" from Trends/Wikipedia providers)
    mark the component "degraded" when no real numbers exist; they contribute
    no fabricated value. Worker-tagged `demand_signal` search items carry no
    numbers and never contribute one.

    Returns {"value": float 0-1, "provenance": "real"|"degraded"|"unavailable",
             "observed_count": int, "degraded_sources": sorted list}.
    """
    observed = []
    degraded_sources = set()
    for item in evidence or []:
        if (item.get("data_mode") == "degraded"
                and item.get("source_type") in DEMAND_SIGNAL_SOURCE_TYPES):
            degraded_sources.add(item.get("source_type"))
        value = _demand_signal_value(item)
        if value is not None:
            observed.append(value)
    if observed:
        return {
            "value": max(observed),
            "provenance": "real",
            "observed_count": len(observed),
            "degraded_sources": sorted(degraded_sources),
        }
    if degraded_sources:
        return {
            "value": 0.0,
            "provenance": "degraded",
            "observed_count": 0,
            "degraded_sources": sorted(degraded_sources),
        }
    return {
        "value": 0.0,
        "provenance": "unavailable",
        "observed_count": 0,
        "degraded_sources": [],
    }


def build_candidates(evidence):
    """Group commercial evidence into candidates by (marketplace, title stem).

    Each candidate keeps the max observed price/sales/reviews, the currency of
    the max-price observation, sorted unique evidence URLs, and the count of
    distinct source domains. Items without a commercial marketplace are
    excluded.
    """
    groups = {}
    for item in evidence or []:
        commercial = _commercial_of(item)
        if not commercial or commercial.get("marketplace") is None:
            continue
        marketplace = commercial["marketplace"]
        stem = _title_stem(item.get("title"))
        key = (marketplace, stem)
        group = groups.get(key)
        if group is None:
            group = groups[key] = {
                "marketplace": marketplace,
                "title_stem": stem,
                "price": None,
                "currency": None,
                "sales_count": None,
                "reviews_count": None,
                "_urls": set(),
                "_domains": set(),
                "_price_origin": None,
                "_sales_origin": None,
                "_reviews_origin": None,
                "_real": False,
            }

        origin = _origin_of(item)
        if origin == "real":
            group["_real"] = True

        price = commercial.get("price")
        if price is not None and (group["price"] is None or price > group["price"]):
            group["price"] = price
            group["currency"] = commercial.get("currency")
            group["_price_origin"] = origin
        sales = commercial.get("sales_count")
        if sales is not None and (group["sales_count"] is None
                                 or sales > group["sales_count"]):
            group["sales_count"] = sales
            group["_sales_origin"] = origin
        reviews = commercial.get("reviews_count")
        if reviews is not None and (group["reviews_count"] is None
                                    or reviews > group["reviews_count"]):
            group["reviews_count"] = reviews
            group["_reviews_origin"] = origin

        url = item.get("url")
        if url:
            group["_urls"].add(url)
        domain = item.get("source")
        if domain:
            group["_domains"].add(domain)

    candidates = []
    for key in sorted(groups):
        group = groups[key]
        candidates.append({
            "marketplace": group["marketplace"],
            "title_stem": group["title_stem"],
            "price": group["price"],
            "currency": group["currency"],
            "sales_count": group["sales_count"],
            "reviews_count": group["reviews_count"],
            "evidence_urls": sorted(group["_urls"]),
            "source_count": len(group["_domains"]),
            "provenance": {
                "price": group["_price_origin"] or "unavailable",
                "sales_count": group["_sales_origin"] or "unavailable",
                "reviews_count": group["_reviews_origin"] or "unavailable",
                "marketplace": "real" if group["_real"] else "derived",
            },
        })
    return candidates


def saturation(evidence):
    """Competition/saturation metric (B4).

    competition_index: distinct commercial evidence URLs.
    saturation_level: "low" (<5), "medium" (5-15), "high" (>15).
    duplicates_by_stem: title_stem -> number of distinct marketplaces selling
    it (>1 means the same product is already sold in several places).
    marketplace_totals_by_marketplace (S3/B4, additive): max observed
    `source_metadata.marketplace_total` per marketplace (e.g. Gumroad's real
    product count for the query); marketplace_total_provenance is "real" when
    observed, "unavailable" otherwise. The level stays on the derived URL
    count; observed breadth is reported here and applied in the competition
    factor (_components).
    """
    urls = set()
    marketplaces_by_stem = {}
    marketplace_totals = {}
    for item in evidence or []:
        commercial = _commercial_of(item)
        if not commercial or commercial.get("marketplace") is None:
            continue
        url = item.get("url")
        if url:
            urls.add(url)
        stem = _title_stem(item.get("title"))
        marketplaces_by_stem.setdefault(stem, set()).add(commercial["marketplace"])

        metadata = item.get("source_metadata")
        if isinstance(metadata, dict):
            total = _observed_nonneg_int(metadata.get("marketplace_total"))
            if total is not None:
                marketplace = commercial["marketplace"]
                if marketplace not in marketplace_totals or total > marketplace_totals[marketplace]:
                    marketplace_totals[marketplace] = total

    competition_index = len(urls)
    if competition_index < 5:
        level = "low"
    elif competition_index <= 15:
        level = "medium"
    else:
        level = "high"

    return {
        "competition_index": competition_index,
        "saturation_level": level,
        "duplicates_by_stem": {
            stem: len(marketplaces)
            for stem, marketplaces in sorted(marketplaces_by_stem.items())
        },
        "marketplace_totals_by_marketplace": dict(sorted(marketplace_totals.items())),
        "marketplace_total_provenance": "real" if marketplace_totals else "unavailable",
    }


def _components(candidate, saturation_result, demand_signal=None):
    """The four 0-1 components of the composite score (B3 formula).

    demand_signal (S2/B2, additive): when provenance is "real", the strongest
    observed demand number adds to the sales/reviews base demand (capped at
    1.0); "degraded"/"unavailable" signals contribute nothing (no fabricated
    value, S5).

    competition_factor: the derived duplicate heuristic, multiplied by the
    observed-breadth penalty MARKETPLACE_TOTAL_CAP / (CAP + marketplace_total)
    when this candidate's marketplace has an observed `marketplace_total`
    (S3/B4, provenance "real"); otherwise the heuristic stands alone.
    """
    sales = candidate.get("sales_count") or 0
    reviews = candidate.get("reviews_count") or 0
    base_demand = min(1.0, sales / DEMAND_SALES_CAP + reviews / DEMAND_REVIEWS_CAP)

    if demand_signal and demand_signal.get("provenance") == "real":
        demand = min(1.0, base_demand + (demand_signal.get("value") or 0.0))
    else:
        demand = base_demand

    duplicates = saturation_result.get("duplicates_by_stem", {}).get(
        candidate["title_stem"], 1
    )
    competition_factor = 1.0 / (1.0 + (duplicates - 1))

    totals = saturation_result.get("marketplace_totals_by_marketplace") or {}
    marketplace_total = totals.get(candidate.get("marketplace"))
    if marketplace_total is not None:
        competition_factor *= MARKETPLACE_TOTAL_CAP / (MARKETPLACE_TOTAL_CAP + marketplace_total)

    price = candidate.get("price")
    if price is not None:
        margin_factor = min(1.0, price / MARGIN_PRICE_CAP)
    else:
        margin_factor = UNKNOWN_PRICE_MARGIN

    legality = (
        1.0 if candidate.get("marketplace") in KNOWN_MARKETPLACES
        else UNKNOWN_MARKETPLACE_LEGALITY
    )
    return demand, competition_factor, margin_factor, legality


def sellability(candidate, saturation_result, demand_signal=None):
    """Composite sellability score 0-10 (B3).

    demand × competition_factor × margin_factor × legality × 10, rounded to
    one decimal. Creation effort is folded into demand/margin proxies (see
    module docstring). demand_signal is the optional observed demand-signal
    measurement from demand_signals(); absent/degraded keeps the formula
    unchanged (backward compatible, additive).
    """
    demand, competition_factor, margin_factor, legality = _components(
        candidate, saturation_result, demand_signal
    )
    return round(demand * competition_factor * margin_factor * legality * 10, 1)


def rank_candidates(evidence):
    """Candidates sorted by sellability desc, then title_stem asc.

    Each ranked candidate carries the score under "sellability" plus its
    components (demand, competition_factor, margin_factor, legality) for
    transparency, the observed marketplace_total (S3/B4), and provenance
    markers for the demand/competition components (S2+S3+S5): each is "real"
    when backed by observed numbers, "derived" for the existing heuristic,
    or "degraded" when the source was blocked. Deterministic: no randomness,
    no time.
    """
    candidates = build_candidates(evidence)
    saturation_result = saturation(evidence)
    demand_signal = demand_signals(evidence)
    marketplace_totals = saturation_result.get("marketplace_totals_by_marketplace") or {}

    duplicates_by_stem = saturation_result.get("duplicates_by_stem", {})

    ranked = []
    for candidate in candidates:
        demand, competition_factor, margin_factor, legality = _components(
            candidate, saturation_result, demand_signal
        )
        # B7/S2: multi-marketplace validation — count of DISTINCT marketplaces
        # whose evidence shares this candidate's title stem (>= 2 validated).
        validated_marketplaces = duplicates_by_stem.get(candidate["title_stem"], 1)
        marketplace_total = marketplace_totals.get(candidate["marketplace"])
        ranked.append({
            **candidate,
            "demand": round(demand, 3),
            "competition_factor": round(competition_factor, 3),
            "margin_factor": round(margin_factor, 3),
            "legality": round(legality, 3),
            "validated_marketplaces": validated_marketplaces,
            "multi_marketplace_validated": validated_marketplaces >= 2,
            "marketplace_total": marketplace_total,
            "provenance": {
                **candidate["provenance"],
                "demand_signal": demand_signal["provenance"],
                "competition": "real" if marketplace_total is not None else "derived",
            },
            "sellability": round(
                demand * competition_factor * margin_factor * legality * 10, 1
            ),
        })

    ranked.sort(key=lambda item: (-item["sellability"], item["title_stem"]))
    return ranked