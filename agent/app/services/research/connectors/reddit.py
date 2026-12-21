"""Reddit social-listening connector (T4 / S4), opt-in via OAuth.

Reddit's API requires an app (client_id + client_secret) and OAuth app-only auth
for read access; the free tier is 100 queries/minute for non-commercial use.
Without credentials the provider is disabled and returns no evidence (an
intentional empty result, not a degraded failure). With credentials it fetches
the OAuth access token, then searches.
"""
import os

from app.services.research.connectors.base import EvidenceProvider, make_evidence

REDDIT_TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
REDDIT_SEARCH_URL = "https://oauth.reddit.com/search.json"
MAX_QUERIES = 2
MAX_LIMIT = 10
MAX_TITLE = 200
USER_AGENT = "ResearchAgent/1.0 (social-listening connector)"


def get_reddit_provider(client=None, timeout=20.0):
    """Build a Reddit provider from environment credentials (opt-in)."""
    enabled = os.getenv("REDDIT_ENABLED", "").strip().lower() in ("1", "true", "yes", "on")
    return RedditProvider(
        client_id=os.getenv("REDDIT_CLIENT_ID", ""),
        client_secret=os.getenv("REDDIT_CLIENT_SECRET", ""),
        enabled=enabled,
        client=client,
        timeout=timeout,
    )


class RedditProvider(EvidenceProvider):
    """Reddit search via the official OAuth API (app-only grant)."""

    name = "reddit"
    evidence_type = "social_signal"
    source_type = "reddit"

    def __init__(self, client_id="", client_secret="", enabled=False,
                 client=None, timeout=20.0):
        self.client_id = client_id or ""
        self.client_secret = client_secret or ""
        self.enabled = enabled
        self._client = client
        self._timeout = timeout

    @property
    def credentials_present(self) -> bool:
        return bool(self.client_id and self.client_secret)

    @staticmethod
    def build_queries(market, target_segment) -> list:
        """Candidate search queries: target segment first, then market (deduped)."""
        queries = []
        seen = set()
        for term in (target_segment, market):
            if not term:
                continue
            cleaned = " ".join(str(term).split())
            if cleaned and cleaned.lower() not in seen:
                seen.add(cleaned.lower())
                queries.append(cleaned)
        return queries[:MAX_QUERIES]

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None) -> list:
        if not self.enabled or not self.credentials_present:
            return []  # disabled by design; not a degraded failure
        token = self._get_access_token()
        items = []
        for query in self.build_queries(market, target_segment):
            items.extend(self._search(area, query, token))
        return items

    def _http(self):
        client = self._client
        owns_client = client is None
        if owns_client:
            import httpx
            client = httpx.Client(timeout=self._timeout, headers={"User-Agent": USER_AGENT})
        return client, owns_client

    def _get_access_token(self) -> str:
        client, owns_client = self._http()
        try:
            response = client.post(
                REDDIT_TOKEN_URL,
                auth=(self.client_id, self.client_secret),
                data={"grant_type": "client_credentials"},
                headers={"User-Agent": USER_AGENT},
            )
            if response.status_code != 200:
                raise RuntimeError(f"Reddit OAuth returned HTTP {response.status_code}")
            token = (response.json() or {}).get("access_token")
            if not token:
                raise RuntimeError("Reddit OAuth response missing access_token")
            return token
        finally:
            if owns_client:
                client.close()

    def _search(self, area, query, token) -> list:
        client, owns_client = self._http()
        try:
            response = client.get(
                REDDIT_SEARCH_URL,
                params={"q": query, "limit": MAX_LIMIT, "sort": "relevance", "t": "year"},
                headers={"Authorization": f"Bearer {token}", "User-Agent": USER_AGENT},
            )
            if response.status_code != 200:
                return []
            children = ((response.json() or {}).get("data") or {}).get("children", []) or []
            return [self._to_evidence(area, query, child["data"])
                    for child in children if child.get("data", {}).get("title")]
        finally:
            if owns_client:
                client.close()

    @staticmethod
    def _to_evidence(area, query, data) -> dict:
        title = str(data.get("title", "")).strip()[:MAX_TITLE]
        url = str(data.get("url", "")).strip()
        score = data.get("score") or 0
        comments = data.get("num_comments") or 0
        subreddit = data.get("subreddit") or ""
        observation = f"Reddit r/{subreddit} '{title}': {score} points, {comments} comments"
        return make_evidence(
            area,
            source="reddit:search",
            url=url,
            title=title,
            observation=observation,
            evidence_type="social_signal",
            source_type="reddit",
            confidence="medium",
            data_mode=None,
            source_metadata={
                "provider": "reddit",
                "query": query,
                "score": score,
                "num_comments": comments,
                "subreddit": subreddit,
                "is_synthetic": False,
            },
        )


__all__ = ["RedditProvider", "get_reddit_provider"]