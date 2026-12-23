"""Pexels stock image fetching with local caching (T2, specs S1/S4).

Free stock photography for product media (S4: stock source chosen by the
user). The API key comes from the ``PEXELS_API_KEY`` environment variable —
no default, never committed.

Graceful degradation is a hard requirement (feature doc, resolved decisions):
missing key, HTTP error, network error, or empty results return ``None`` with
a logged warning — the product builder must never break on image trouble.

Cache: the image file plus a small metadata JSON are stored under the cache
directory keyed by a hash of the query. The directory comes from the
``STOCK_IMAGE_CACHE_DIR`` env var and defaults to ``<backend>/data/stock-cache``,
created on demand. One attempt, 10s timeout, no retries.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

_PEXELS_SEARCH_URL = "https://api.pexels.com/v1/search"
_TIMEOUT_SECONDS = 10.0
_PER_PAGE = 1
_ORIENTATION = "landscape"


def _default_cache_dir() -> Path:
    """Cache directory from STOCK_IMAGE_CACHE_DIR, else <backend>/data/stock-cache."""
    env_value = os.environ.get("STOCK_IMAGE_CACHE_DIR")
    if env_value:
        return Path(env_value)
    return Path(__file__).resolve().parents[2] / "data" / "stock-cache"


def _cache_paths(query: str, cache_dir: Path) -> tuple[Path, Path]:
    """Cache file pair for a query: (<hash>.jpg, <hash>.json)."""
    digest = hashlib.sha256(query.strip().lower().encode("utf-8")).hexdigest()
    return cache_dir / f"{digest}.jpg", cache_dir / f"{digest}.json"


def _read_cache(image_path: Path, meta_path: Path) -> dict | None:
    """Return the cached image dict, or None when the cache is absent/corrupt."""
    try:
        if not (image_path.exists() and meta_path.exists()):
            return None
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        data = image_path.read_bytes()
    except (OSError, ValueError):
        logger.warning("Stock image cache unreadable; refetching")
        return None
    if not data:
        return None
    return {
        "bytes": data,
        "photographer": str(meta.get("photographer") or ""),
        "photographer_url": str(meta.get("photographer_url") or ""),
        "width": int(meta.get("width") or 0),
        "height": int(meta.get("height") or 0),
    }


def _write_cache(image_path: Path, meta_path: Path, image: dict) -> None:
    """Best-effort cache write; failures log a warning and never break the fetch."""
    try:
        cache_dir = image_path.parent
        cache_dir.mkdir(parents=True, exist_ok=True)
        meta = {
            "photographer": image.get("photographer", ""),
            "photographer_url": image.get("photographer_url", ""),
            "width": image.get("width", 0),
            "height": image.get("height", 0),
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        image_path.write_bytes(image["bytes"])
    except OSError:
        logger.warning("Could not write stock image cache for %s", image_path, exc_info=True)


def _search_and_download(query: str, api_key: str) -> dict | None:
    """Search Pexels (per_page=1, landscape) and download the top photo.

    Uses ``photos[0].src.large2x`` with ``large`` as fallback. Raises on
    HTTP/network errors; returns None for empty results or unusable photos.
    """
    with httpx.Client(timeout=_TIMEOUT_SECONDS) as client:
        response = client.get(
            _PEXELS_SEARCH_URL,
            headers={"Authorization": api_key},
            params={"query": query, "per_page": _PER_PAGE, "orientation": _ORIENTATION},
        )
        response.raise_for_status()
        payload = response.json() or {}
        photos = payload.get("photos") or []
        if not photos:
            logger.warning("Pexels returned no photos for %r", query)
            return None
        photo = photos[0]
        src = photo.get("src") or {}
        image_url = src.get("large2x") or src.get("large")
        if not image_url:
            logger.warning("Pexels photo for %r has no usable URL", query)
            return None
        image_response = client.get(image_url)
        image_response.raise_for_status()
        data = image_response.content
        if not data:
            logger.warning("Empty image body downloaded for %r", query)
            return None
        return {
            "bytes": data,
            "photographer": str(photo.get("photographer") or ""),
            "photographer_url": str(photo.get("photographer_url") or ""),
            "width": int(photo.get("width") or 0),
            "height": int(photo.get("height") or 0),
        }


def fetch_image(query: str, cache_dir: Path | None = None) -> dict | None:
    """Fetch one stock photo for ``query``; return the parsed image or None.

    Never raises: every failure mode (missing key, HTTP/network error, empty
    results) logs a warning and returns None so products degrade gracefully.
    Results are cached under the cache directory keyed by a query hash.
    """
    query = str(query or "").strip()
    if not query:
        return None
    api_key = os.environ.get("PEXELS_API_KEY")
    if not api_key:
        logger.warning("PEXELS_API_KEY is not set; stock image %r skipped", query)
        return None
    cache_dir = Path(cache_dir) if cache_dir is not None else _default_cache_dir()
    image_path, meta_path = _cache_paths(query, cache_dir)
    cached = _read_cache(image_path, meta_path)
    if cached is not None:
        return cached
    try:
        image = _search_and_download(query, api_key)
    except Exception:
        logger.warning("Stock image fetch failed for %r", query, exc_info=True)
        return None
    if image is None:
        return None
    _write_cache(image_path, meta_path, image)
    return image