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
import re
import unicodedata
from urllib.parse import urlparse

from app.services.research.commercial_extraction import MARKETPLACE_DOMAINS

# Canonical marketplace names produced by commercial extraction.
KNOWN_MARKETPLACES = frozenset({
    "Gumroad", "Etsy", "Hotmart", "MercadoLibre", "AppSumo",
    "eBay", "Amazon", "Shopify", "Kiwify", "Payhip",
})

TITLE_STEM_LENGTH = 40

# Demand/margin normalization constants (documented formula, B3).
DEMAND_SALES_CAP = 500
DEMAND_REVIEWS_CAP = 2000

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

# Real platform fees (R4 / S2): documented public fee constants, provenance
# "derived" (published fee schedules, not observed transactions). Keyed by
# lowercase marketplace name; lookup is case-insensitive. Marketplaces not
# listed here have unknown fees: economics marks them "unavailable" and the
# degraded margin contributes 0.0 — nothing is fabricated.
# Wave 2 T1 (S1): multi-marketplace expansion — sellability no longer collapses
# to 0.0 outside Gumroad. Each entry carries its public fee structure and
# provenance; the {rate, fixed} shape and economics() semantics are unchanged
# (net = price * (1 - rate) - fixed), and unknown-marketplace fallback
# semantics are untouched.
PLATFORM_FEES = {
    # Gumroad: 10% flat fee, no per-sale fixed fee. Public rates, 2026-12.
    "gumroad": {"rate": 0.10, "fixed": 0.0},
    # Etsy: 6.5% transaction fee + ~3% payment processing (rate 0.095) +
    # $0.20 listing fee + $0.25 currency-conversion/collection fee
    # (fixed 0.45). Effective ~9.5% proportional plus the fixed component
    # (~11.75% at $20, ~9.5% at higher prices). Public rates, 2026-12.
    "etsy": {"rate": 0.095, "fixed": 0.45},
    # Hotmart: ~9.9% standard fee. The fixed per-sale fee varies by price/plan
    # and is approximated by the rate alone here (no fixed component). Public
    # rates, 2026-12.
    "hotmart": {"rate": 0.099, "fixed": 0.0},
    # Kiwify: ~9.99% standard-plan fee. The fixed per-sale fee varies by plan
    # and is approximated by the rate alone here. Public rates, 2026-12.
    "kiwify": {"rate": 0.0999, "fixed": 0.0},
    # Payhip: 5% free-plan fee (Plus plan 2%, Pro plan 0%); the conservative
    # free-plan rate is used. No per-sale fixed fee. Public rates, 2026-12.
    "payhip": {"rate": 0.05, "fixed": 0.0},
}

# Feasibility (R3 / S1): deterministic buildability scoring over measurable
# signals only. Base is neutral (5.0) because creation effort is not
# observable from current sources and is declared as a limitation instead.
FEASIBILITY_BASE_SCORE = 5.0
FEASIBILITY_REAL_PRICE_BONUS = 2.0
FEASIBILITY_LOW_SATURATION_BONUS = 2.0
FEASIBILITY_HIGH_SATURATION_PENALTY = 2.0
FEASIBILITY_MULTI_MARKETPLACE_BONUS = 1.0
FEASIBILITY_LIMITATIONS = [
    "complexity/tooling/time not observable from current sources",
]

# Audience/channel keywords (R6 / S3): scanned case-insensitively over
# title+observation+url of the evidence items. "twitter/x" matches both the
# word "twitter" and the x.com domain; "forums" matches foro/foros/forum.
CHANNEL_KEYWORDS = {
    "reddit": ("reddit",),
    "instagram": ("instagram",),
    "tiktok": ("tiktok",),
    "youtube": ("youtube",),
    "twitter/x": ("twitter", "x.com"),
    "facebook": ("facebook",),
    "discord": ("discord",),
    "forums": ("foro", "foros", "forum", "forums"),
}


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


# Relevance filtering (odd/tasks/research-pipeline-quality.md S2): candidates
# whose titles do not relate to the request must not rank. Deterministic
# token match against the candidate title stem; no LLM, no randomness.
RELEVANCE_STOPWORDS = frozenset({
    "de", "del", "la", "las", "el", "los", "en", "con", "por", "para",
    "y", "o", "un", "una", "unos", "unas", "que", "se", "su", "al",
    "the", "for", "and", "of", "in", "on", "a", "to", "con",
})


def relevance_terms(*texts):
    """Significant lowercase tokens from the given texts (accent-normalized,
    stopwords and tokens shorter than 3 chars removed). Deterministic."""
    terms = set()
    for text in texts:
        if not text:
            continue
        normalized = unicodedata.normalize("NFD", text.lower())
        without_marks = "".join(
            char for char in normalized if not unicodedata.combining(char)
        )
        for token in re.split(r"[^a-z0-9]+", without_marks):
            if len(token) >= 3 and token not in RELEVANCE_STOPWORDS:
                terms.add(token)
    return terms


def candidate_is_relevant(candidate, terms):
    """True when any relevance term matches the candidate's title stem: whole
    word, or a 6-char prefix (Spanish inflection — «electricistas» must match
    «electricidad», same rule as the hotmart category connector, wave 8 T3).
    Empty terms keep every candidate (no filter applied)."""
    if not terms:
        return True
    stem_words = (candidate.get("title_stem") or "").split()
    for term in terms:
        if term in stem_words:
            return True
        if len(term) > 6 and any(
            word.startswith(term[:6]) for word in stem_words
        ):
            return True
    return False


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


def _marketplace_from_host(url):
    """Marketplace name for a URL host via suffix match (wave 8 T1).

    Subdomains match: `maiastudios.itch.io` -> itch.io. Returns None for
    unknown hosts; nothing is inferred from path or content.
    """
    if not url:
        return None
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return None
    if not host:
        return None
    for domain, marketplace in MARKETPLACE_DOMAINS.items():
        if host == domain or host.endswith("." + domain):
            return marketplace
    return None


def _facts_commercial(item):
    """Commercial dict synthesized from observed facts, or None (wave 8 T1).

    Requires an observed numeric price (bool rejected) and a known marketplace
    host. The caller only reaches this when the connector commercial bucket has
    no marketplace. Every absent field stays None — nothing fabricated.
    """
    facts = item.get("facts")
    if not isinstance(facts, dict):
        return None
    price = facts.get("price")
    if not isinstance(price, (int, float)) or isinstance(price, bool):
        return None
    marketplace = _marketplace_from_host(item.get("url"))
    if marketplace is None:
        return None
    return {
        "marketplace": marketplace,
        "price": price,
        "currency": facts.get("currency"),
        "sales_count": facts.get("sales_count"),
        "reviews_count": facts.get("reviews_count"),
    }


def build_candidates(evidence):
    """Group commercial evidence into candidates by (marketplace, title stem).

    Each candidate keeps the max observed price/sales/reviews, the currency of
    the max-price observation, sorted unique evidence URLs, and the count of
    distinct source domains. Items without a commercial marketplace are
    excluded — except (wave 8 T1) items carrying observed numeric facts with a
    known marketplace host: crawled product pages (itch.io price/ratings) seed
    candidates too, and the connector bucket still wins when present.
    """
    groups = {}
    for item in evidence or []:
        commercial = _commercial_of(item)
        marketplace = commercial.get("marketplace") if commercial else None
        if marketplace is None:
            commercial = _facts_commercial(item)
            marketplace = commercial.get("marketplace") if commercial else None
            if marketplace is None:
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


def economics(candidate):
    """Real economics model (R4 / S2): net revenue and margin from real price.

    Returns {price, currency, platform_fee_rate, net_after_fees, margin,
    cost_basis: 0.0, provenance} or None when price is None (no fabricated
    economics). cost_basis is 0.0 because no cost data source exists yet;
    margin = net_after_fees / price. Platform fees come from PLATFORM_FEES
    (documented public constants, provenance "derived"). Marketplaces with no
    documented fee get provenance "unavailable" with None fee/net/margin —
    the degraded margin then contributes 0.0 to the score (S5/S6).
    """
    price = candidate.get("price")
    if price is None:
        return None
    marketplace = (candidate.get("marketplace") or "").lower()
    fees = PLATFORM_FEES.get(marketplace)
    cost_basis = 0.0
    if fees is None:
        return {
            "price": price,
            "currency": candidate.get("currency"),
            "platform_fee_rate": None,
            "net_after_fees": None,
            "margin": None,
            "cost_basis": cost_basis,
            "provenance": "unavailable",
        }
    net_after_fees = round(price * (1.0 - fees["rate"]) - fees["fixed"], 2)
    margin = round(net_after_fees / price, 4) if price else 0.0
    return {
        "price": price,
        "currency": candidate.get("currency"),
        "platform_fee_rate": fees["rate"],
        "net_after_fees": net_after_fees,
        "margin": margin,
        "cost_basis": cost_basis,
        "provenance": "derived",
    }


def feasibility(candidate, competition_context=None):
    """Buildability score 0-10 over measurable signals only (R3 / S1).

    competition_context is the saturation() result (saturation_level and
    duplicates_by_stem). Documented deterministic rules over the observable
    signals — real price present, saturation level, multi-marketplace
    validation — on a neutral base of FEASIBILITY_BASE_SCORE (creation effort
    is not observable from current sources and is declared as a limitation,
    never fabricated). Provenance "derived".
    """
    context = competition_context or {}
    factors = []
    score = FEASIBILITY_BASE_SCORE

    if candidate.get("price") is not None:
        score += FEASIBILITY_REAL_PRICE_BONUS
        factors.append(
            f"Precio real observado: ancla de valor clara "
            f"(+{FEASIBILITY_REAL_PRICE_BONUS})."
        )

    level = context.get("saturation_level")
    if level == "low":
        score += FEASIBILITY_LOW_SATURATION_BONUS
        factors.append(
            f"Saturación baja: oportunidad abierta "
            f"(+{FEASIBILITY_LOW_SATURATION_BONUS})."
        )
    elif level == "high":
        score -= FEASIBILITY_HIGH_SATURATION_PENALTY
        factors.append(
            f"Saturación alta: mercado saturado "
            f"(-{FEASIBILITY_HIGH_SATURATION_PENALTY})."
        )

    duplicates = (context.get("duplicates_by_stem") or {}).get(
        candidate.get("title_stem"), 1
    )
    if duplicates >= 2:
        score += FEASIBILITY_MULTI_MARKETPLACE_BONUS
        factors.append(
            f"Validado en {duplicates} marketplaces (+"
            f"{FEASIBILITY_MULTI_MARKETPLACE_BONUS})."
        )

    return {
        "score": max(0.0, min(10.0, round(score, 1))),
        "factors": factors,
        "limitations": list(FEASIBILITY_LIMITATIONS),
        "provenance": "derived",
    }


def audience_channels(evidence_items):
    """Audience/channel signals (R6 / S3): keyword scan over evidence.

    Scans CHANNEL_KEYWORDS case-insensitively over title+observation+url of
    each evidence item; `mentions` counts evidence items mentioning the
    channel. Returns {channels: [{name, mentions}] sorted by mentions desc
    then name asc, total_mentions, provenance: "derived"}. Only derived from
    collected evidence; channels without mentions are omitted, never invented.
    """
    mentions = {name: 0 for name in CHANNEL_KEYWORDS}
    for item in evidence_items or []:
        text = " ".join(
            str(item.get(key) or "") for key in ("title", "observation", "url")
        ).lower()
        if not text.strip():
            continue
        for name, keywords in CHANNEL_KEYWORDS.items():
            if any(keyword in text for keyword in keywords):
                mentions[name] += 1
    channels = [
        {"name": name, "mentions": count}
        for name, count in mentions.items() if count > 0
    ]
    channels.sort(key=lambda channel: (-channel["mentions"], channel["name"]))
    return {
        "channels": channels,
        "total_mentions": sum(channel["mentions"] for channel in channels),
        "provenance": "derived",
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

    margin_factor (R4 / S2): from real economics — with a real price and a
    documented platform fee, clamp(margin, 0.0, 1.0); with a price but no
    documented fee, the degraded margin contributes 0.0; without price, the
    UNKNOWN_PRICE_MARGIN fallback stands (provenance unavailable).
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

    econ = economics(candidate)
    if econ is None:
        # No price: neutral fallback, provenance unavailable.
        margin_factor = UNKNOWN_PRICE_MARGIN
    elif econ["provenance"] == "unavailable":
        # Price observed but marketplace fee unknown: nothing fabricated,
        # the degraded margin contributes 0.0 (S5/S6).
        margin_factor = 0.0
    else:
        margin_factor = max(0.0, min(1.0, econ["margin"]))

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

    Phase 5 (T1, additive): each ranked candidate also carries `economics`
    (R4/S2), `feasibility` (R3/S1) and `audience_channels` (R6/S3, scanned
    over the evidence items sharing its title stem), each with honest
    provenance.
    """
    candidates = build_candidates(evidence)
    saturation_result = saturation(evidence)
    demand_signal = demand_signals(evidence)
    marketplace_totals = saturation_result.get("marketplace_totals_by_marketplace") or {}

    duplicates_by_stem = saturation_result.get("duplicates_by_stem", {})

    items_by_stem = {}
    for item in evidence or []:
        items_by_stem.setdefault(_title_stem(item.get("title")), []).append(item)

    ranked = []
    for candidate in candidates:
        demand, competition_factor, margin_factor, legality = _components(
            candidate, saturation_result, demand_signal
        )
        # B7/S2: multi-marketplace validation — count of DISTINCT marketplaces
        # whose evidence shares this candidate's title stem (>= 2 validated).
        validated_marketplaces = duplicates_by_stem.get(candidate["title_stem"], 1)
        marketplace_total = marketplace_totals.get(candidate["marketplace"])
        econ = economics(candidate)
        ranked.append({
            **candidate,
            "economics": econ,
            "feasibility": feasibility(candidate, saturation_result),
            "audience_channels": audience_channels(
                items_by_stem.get(candidate["title_stem"], [])
            ),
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
                "economics": econ["provenance"] if econ else "unavailable",
            },
            "sellability": round(
                demand * competition_factor * margin_factor * legality * 10, 1
            ),
        })

    ranked.sort(key=lambda item: (-item["sellability"], item["title_stem"]))
    return ranked