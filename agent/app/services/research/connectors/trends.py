"""Google Trends connector (T1 / S1, S3, S4; wave-3 T1).

pytrends 4.9.2 passes the removed urllib3 1.x kwarg ``method_whitelist`` to
``urllib3.util.retry.Retry``; under urllib3 2.x that raises TypeError before
any request is made. ``install_urllib3_retry_compat`` translates the kwarg to
``allowed_methods`` so pytrends can run.

Wave-3 T1 (S1/D7): the research geography is mapped to a deterministic
ISO-3166 alpha-2 code via ``GEOGRAPHY_ISO2`` / ``resolve_geo_code`` and sent
as pytrends' ``geo`` parameter, so interest is local, not worldwide. An
unknown geography keeps ``geo=""`` (worldwide fallback) — never fabricated.

Everything is wrapped in try/except: missing pytrends (ImportError), Google
HTTP errors (currently HTTP 400 in this environment) and empty payloads all
degrade to a provenance-marked note. Real interest numbers only when
actually returned.
"""
import unicodedata

from app.services.research.connectors.base import EvidenceProvider, make_evidence

TRENDS_EXPLORE_URL = "https://trends.google.com/trends/explore"
MAX_KEYWORDS = 3
MAX_POINTS_KEPT = 12
MAX_RELATED_KEPT = 5

_COMPAT_INSTALLED = False

# Deterministic geography-name -> ISO-3166 alpha-2 map (wave-3 T1 / S1).
# Keys are stored accent-free and lowercase; lookup normalizes the input the
# same way, so "México", "mexico" and "MEXICO" all resolve. Spanish and
# English variants of common names are both mapped; anything unmapped keeps
# the worldwide fallback (``geo=""``) instead of being guessed.
GEOGRAPHY_ISO2 = {
    # Latin America (the product's core region)
    "argentina": "AR",
    "bolivia": "BO",
    "brasil": "BR",
    "brazil": "BR",
    "chile": "CL",
    "colombia": "CO",
    "costa rica": "CR",
    "cuba": "CU",
    "ecuador": "EC",
    "el salvador": "SV",
    "estados unidos": "US",
    "guatemala": "GT",
    "honduras": "HN",
    "mexico": "MX",
    "nicaragua": "NI",
    "panama": "PA",
    "paraguay": "PY",
    "peru": "PE",
    "puerto rico": "PR",
    "republica dominicana": "DO",
    "dominican republic": "DO",
    "uruguay": "UY",
    "venezuela": "VE",
    # Iberia / Europe
    "espana": "ES",
    "spain": "ES",
    "portugal": "PT",
    "francia": "FR",
    "france": "FR",
    "alemania": "DE",
    "germany": "DE",
    "italia": "IT",
    "italy": "IT",
    "reino unido": "GB",
    "united kingdom": "GB",
    "uk": "GB",
    "paises bajos": "NL",
    "netherlands": "NL",
    "belgica": "BE",
    "belgium": "BE",
    "suiza": "CH",
    "switzerland": "CH",
    "austria": "AT",
    "polonia": "PL",
    "poland": "PL",
    "rusia": "RU",
    "russia": "RU",
    "ucrania": "UA",
    "ukraine": "UA",
    "turquia": "TR",
    "turkey": "TR",
    "grecia": "GR",
    "greece": "GR",
    "suecia": "SE",
    "sweden": "SE",
    "noruega": "NO",
    "norway": "NO",
    "dinamarca": "DK",
    "denmark": "DK",
    "finlandia": "FI",
    "finland": "FI",
    "irlanda": "IE",
    "ireland": "IE",
    "hungria": "HU",
    "hungary": "HU",
    "republica checa": "CZ",
    "czech republic": "CZ",
    "czechia": "CZ",
    # Americas (non-Latin) / global
    "usa": "US",
    "us": "US",
    "united states": "US",
    "eeuu": "US",
    "canada": "CA",
    "sudafrica": "ZA",
    "south africa": "ZA",
    # Asia / Oceania / Middle East
    "china": "CN",
    "india": "IN",
    "japon": "JP",
    "japan": "JP",
    "corea del sur": "KR",
    "south korea": "KR",
    "korea": "KR",
    "indonesia": "ID",
    "malasia": "MY",
    "malaysia": "MY",
    "filipinas": "PH",
    "philippines": "PH",
    "vietnam": "VN",
    "tailandia": "TH",
    "thailand": "TH",
    "singapur": "SG",
    "singapore": "SG",
    "israel": "IL",
    "australia": "AU",
    "nueva zelanda": "NZ",
    "new zealand": "NZ",
}

_KNOWN_ISO2_CODES = frozenset(GEOGRAPHY_ISO2.values())


def _normalize_geography(geography) -> str:
    """Accent-free, whitespace-collapsed, lowercase key for map lookup."""
    decomposed = unicodedata.normalize("NFD", str(geography))
    stripped = "".join(
        ch for ch in decomposed if unicodedata.category(ch) != "Mn"
    )
    return " ".join(stripped.split()).casefold()


def resolve_geo_code(geography) -> str:
    """Deterministic geography-name -> ISO-3166 alpha-2 code (wave-3 T1).

    Returns "" for empty/unknown geographies (worldwide fallback — pytrends
    treats ``geo=""`` as worldwide interest). Already-supplied alpha-2 codes
    present in the map are passed through unchanged; arbitrary 2-letter
    strings are NOT treated as codes.
    """
    if not geography:
        return ""
    key = _normalize_geography(geography)
    if not key:
        return ""
    if key in GEOGRAPHY_ISO2:
        return GEOGRAPHY_ISO2[key]
    if len(key) == 2 and key.isalpha():
        code = key.upper()
        if code in _KNOWN_ISO2_CODES:
            return code
    return ""


def install_urllib3_retry_compat() -> bool:
    """Patch urllib3 Retry to accept pytrends' legacy ``method_whitelist``.

    Returns True when the shim is active (or already installed). Idempotent;
    never raises.
    """
    global _COMPAT_INSTALLED
    if _COMPAT_INSTALLED:
        return True
    try:
        from urllib3.util.retry import Retry
    except ImportError:
        return False

    original_init = Retry.__init__

    def _compat_init(self, *args, **kwargs):
        if "method_whitelist" in kwargs:
            whitelist = kwargs.pop("method_whitelist")
            if "allowed_methods" not in kwargs:
                kwargs["allowed_methods"] = whitelist
        original_init(self, *args, **kwargs)

    Retry.__init__ = _compat_init
    _COMPAT_INSTALLED = True
    return True


class TrendsProvider(EvidenceProvider):
    """Google Trends interest-over-time and related-queries connector."""

    name = "google_trends"
    evidence_type = "trend_signal"
    source_type = "trend_signal"

    @staticmethod
    def build_keywords(market, target_segment) -> list:
        """Candidate keywords: target segment first, then market (deduped)."""
        keywords = []
        seen = set()
        for term in (target_segment, market):
            if not term:
                continue
            cleaned = " ".join(str(term).split())
            if cleaned and cleaned.lower() not in seen:
                seen.add(cleaned.lower())
                keywords.append(cleaned)
        return keywords[:MAX_KEYWORDS]

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None) -> list:
        keywords = self.build_keywords(market, target_segment)
        if not keywords:
            return []
        try:
            data = self._fetch(keywords, geography)
        except ImportError:
            return [self.degraded(
                area,
                reason="pytrends_not_installed",
                detail="pytrends is not available in this environment",
            )]
        except Exception as exc:
            # Google currently returns HTTP 400 in this environment; any
            # other failure degrades the same way.
            return [self.degraded(
                area,
                reason=f"{type(exc).__name__}",
                detail=str(exc)[:200],
            )]

        interest = (data or {}).get("interest") or {}
        if not interest:
            return [self.degraded(
                area,
                reason="google_trends_empty_payload",
                detail="Google Trends returned no interest data (blocked/400)",
            )]
        related = (data or {}).get("related") or {}
        geo_code = (data or {}).get("geo", "")
        return self._to_evidence(area, keywords, geography, interest, related,
                                 geo_code=geo_code)

    def _fetch(self, keywords, geography) -> dict:
        """Live pytrends query, normalized to plain data (no pandas downstream).

        Wave-3 T1 (S1/D7): the research geography is mapped to an ISO-3166
        alpha-2 code and sent as ``geo`` so interest is local; unknown
        geography keeps ``geo=""`` (worldwide fallback).
        """
        install_urllib3_retry_compat()
        from pytrends.request import TrendReq

        geo_code = resolve_geo_code(geography)
        trends = TrendReq(hl="es", tz=0, timeout=(5, 10), retries=1)
        trends.build_payload(keywords, timeframe="today 12-m", geo=geo_code)
        interest_df = trends.interest_over_time()
        related = trends.related_queries()
        return {
            "interest": self._normalize_interest(interest_df),
            "related": self._normalize_related(related),
            "geo": geo_code,
        }

    @staticmethod
    def _normalize_interest(df) -> dict:
        """DataFrame -> {keyword: [{period, value}, ...]} (best effort)."""
        normalized = {}
        try:
            if df is None or df.empty:
                return normalized
            frame = df.reset_index()
            period_col = frame.columns[0]
            for column in list(frame.columns)[1:]:
                if column == "isPartial":
                    continue
                points = []
                for _, row in frame.iterrows():
                    try:
                        value = float(row[column])
                    except (TypeError, ValueError):
                        continue
                    points.append({"period": str(row[period_col]), "value": value})
                if points:
                    normalized[str(column)] = points
        except Exception:
            return normalized
        return normalized

    @staticmethod
    def _normalize_related(related, limit=MAX_RELATED_KEPT) -> dict:
        """related_queries() -> {keyword: {top: [...], rising: [...]}}."""
        normalized = {}
        for keyword, queries in (related or {}).items():
            entry = {}
            for kind in ("top", "rising"):
                df = (queries or {}).get(kind)
                rows = []
                try:
                    if df is not None and not df.empty:
                        for _, row in df.head(limit).iterrows():
                            try:
                                value = float(row["value"])
                            except (TypeError, ValueError, KeyError):
                                value = None
                            rows.append({"query": str(row["query"]), "value": value})
                except Exception:
                    rows = []
                entry[kind] = rows
            normalized[str(keyword)] = entry
        return normalized

    def _to_evidence(self, area, keywords, geography, interest, related,
                     geo_code="") -> list:
        evidence_items = []
        for keyword in keywords:
            points = interest.get(keyword) or []
            if not points:
                continue
            values = [p["value"] for p in points]
            latest = values[-1]
            average = round(sum(values) / len(values), 2)
            top_queries = ((related.get(keyword) or {}).get("top") or [])[:MAX_RELATED_KEPT]
            observation = (
                f"Google Trends '{keyword}': latest interest index {latest:g}, "
                f"average {average:g} over {len(points)} periods"
            )
            if top_queries:
                observation += "; top related queries: " + ", ".join(
                    str(q["query"]) for q in top_queries[:3]
                )
            if geography:
                observation += f" (context geography: {geography})"
            evidence_items.append(make_evidence(
                area,
                source=f"{self.name}:explore",
                url=f"{TRENDS_EXPLORE_URL}?q={keyword}",
                title=f"Google Trends: {keyword}",
                observation=observation,
                evidence_type=self.evidence_type,
                source_type=self.source_type,
                confidence="medium",
                data_mode=None,
                source_metadata={
                    "provider": self.name,
                    "keyword": keyword,
                    "geo_code": geo_code,
                    "interest_summary": {
                        "latest": latest,
                        "average": average,
                        "periods": len(points),
                    },
                    "interest_points": points[-MAX_POINTS_KEPT:],
                    "related_queries": top_queries,
                    "geography_context": geography,
                },
            ))
        if not evidence_items:
            return [self.degraded(
                area,
                reason="google_trends_no_keyword_data",
                detail="no interest data for any candidate keyword",
            )]
        return evidence_items


__all__ = ["TrendsProvider", "install_urllib3_retry_compat",
           "GEOGRAPHY_ISO2", "resolve_geo_code"]