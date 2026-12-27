"""Shared URL dedup key (S4, odd/tasks/research-wave-1.md T2).

Three different URL keys used to coexist: the adapter deduped by the full
lowercase URL, the worker by a query-stripped key, and the graph-level
``merge_evidence`` dropped only ``#fragment`` and kept query strings. The same
page therefore arrived as duplicate evidence depending on the layer.

One pure function normalizes every layer onto the same key: lowercase, strip
scheme and leading ``www.``, strip trailing slashes, and drop the query string
and the fragment. Deterministic; importable by the worker, the adapter and the
graph state without cycles.
"""


def normalized_url_key(url) -> str:
    """Canonical dedup key for an evidence URL. Returns "" for absent URLs."""
    if not url:
        return ""
    text = str(url).strip().lower()
    # Drop fragment, then query string (S4: query params are tracking noise).
    text = text.split("#", 1)[0]
    text = text.split("?", 1)[0]
    # Strip scheme (http(s)://, mock://, ...) and leading www.
    if "://" in text:
        text = text.split("://", 1)[1]
    if text.startswith("www."):
        text = text[len("www."):]
    # Strip trailing slashes so /page and /page/ collapse.
    return text.rstrip("/")