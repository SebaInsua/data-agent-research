"""Wikipedia pageviews connector (T2 / S1, S3, S4).

REST pageviews per article as a demand-trend proxy. Wikimedia requires a
descriptive User-Agent; article titles are normalized from the market /
target segment. Non-200 responses (this environment returns 404/403) and
network errors degrade to a provenance-marked note. Real view counts only
when actually returned.
"""
from datetime import datetime, timezone
from urllib.parse import quote

from app.services.research.connectors.base import EvidenceProvider, make_evidence

USER_AGENT = (
    "DataAgentResearch/1.0 (digital product research agent; "
    "https://example.org/data-agent-research; contact: research@example.org)"
)
API_ROOT = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article"
REQUEST_TIMEOUT = 8
MAX_CANDIDATES = 2
WINDOW_MONTHS = 12

# Spanish/English function words that rarely name a Wikipedia article on their
# own. Stripped so the significant keywords of a market/segment survive.
STOPWORDS = frozenset({
    "de", "del", "la", "las", "el", "los", "en", "y", "o", "u", "a", "para",
    "con", "por", "un", "una", "unos", "unas", "se", "su", "sus", "como",
    "mas", "más", "the", "of", "and", "for", "with", "in", "on", "a",
})


def _http_get(url, headers=None, timeout=REQUEST_TIMEOUT):
    """Single HTTP seam so tests can monkeypatch it deterministically."""
    import requests
    return requests.get(url, headers=headers, timeout=timeout)


def _candidate_titles(market, target_segment) -> list:
    """Normalize market/target segment into candidate article titles.

    Whole phrases ("Plantillas de Notion") rarely exist as Wikipedia articles,
    so we extract the significant words (stopwords removed) and try those.
    Market terms come first so the most relevant keywords win the limited
    MAX_CANDIDATES slots. Each title is capitalized on the first letter.
    """
    candidates = []
    seen = set()
    for term in (market, target_segment):
        if not term:
            continue
        for word in str(term).split():
            cleaned = word.strip(".,;:!?()[]{}\"'")
            if not cleaned or cleaned.lower() in STOPWORDS:
                continue
            title = cleaned[0].upper() + cleaned[1:]
            if title.lower() not in seen:
                seen.add(title.lower())
                candidates.append(title)
    return candidates[:MAX_CANDIDATES]


def _monthly_window(months=WINDOW_MONTHS) -> tuple:
    """(start, end) YYYYMM strings covering the last `months` completed months."""
    now = datetime.now(timezone.utc)
    end_year, end_month = now.year, now.month - 1
    if end_month == 0:
        end_month = 12
        end_year -= 1
    start_month, start_year = end_month - months + 1, end_year
    while start_month <= 0:
        start_month += 12
        start_year -= 1
    return f"{start_year}{start_month:02d}", f"{end_year}{end_month:02d}"


class WikipediaPageviewsProvider(EvidenceProvider):
    """Monthly pageviews per Wikipedia article as a demand-trend proxy."""

    name = "wikipedia_pageviews"
    evidence_type = "pageviews"
    source_type = "pageviews"

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None) -> list:
        candidates = _candidate_titles(market, target_segment)
        if not candidates:
            return []
        lang = (language or "es").split("-")[0].lower() or "es"
        start, end = _monthly_window()
        results = []
        failures = []
        for title in candidates:
            wiki_path = quote(title.replace(" ", "_"))
            article_url = f"https://{lang}.wikipedia.org/wiki/{wiki_path}"
            api_url = (
                f"{API_ROOT}/{lang}.wikipedia.org/all-access/user/"
                f"{wiki_path}/monthly/{start}01/{end}01"
            )
            headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
            try:
                response = _http_get(api_url, headers=headers, timeout=REQUEST_TIMEOUT)
            except Exception as exc:
                failures.append(f"{title}: {type(exc).__name__}")
                continue
            status = getattr(response, "status_code", None)
            if status != 200:
                failures.append(f"{title}: HTTP {status}")
                continue
            try:
                payload = response.json()
            except Exception:
                failures.append(f"{title}: invalid JSON")
                continue
            views = self._extract_views((payload or {}).get("items") or [])
            if not views:
                failures.append(f"{title}: no pageview data")
                continue
            results.append(self._to_evidence(area, lang, title, article_url, views))
        if not results:
            return [self.degraded(
                area,
                reason="wikipedia_pageviews_unavailable",
                detail="; ".join(failures)[:200],
            )]
        return results

    @staticmethod
    def _extract_views(items) -> list:
        """API items -> [{month, views}, ...] with real values only."""
        views = []
        for item in items:
            try:
                views.append({
                    "month": str(item.get("timestamp", ""))[:8],
                    "views": int(item.get("views")),
                })
            except (TypeError, ValueError):
                continue
        return views

    def _to_evidence(self, area, lang, title, article_url, views) -> dict:
        total = sum(v["views"] for v in views)
        latest = views[-1]["views"]
        observation = (
            f"Wikipedia pageviews for '{title}' ({lang}.wikipedia.org): "
            f"{total} views across {len(views)} months, latest month {latest}"
        )
        return make_evidence(
            area,
            source=f"{self.name}:{title}",
            url=article_url,
            title=f"Wikipedia pageviews: {title}",
            observation=observation,
            evidence_type=self.evidence_type,
            source_type=self.source_type,
            confidence="medium",
            data_mode=None,
            source_metadata={
                "provider": self.name,
                "title": title,
                "language": lang,
                "total_views": total,
                "months": views,
            },
        )


__all__ = ["WikipediaPageviewsProvider", "USER_AGENT"]