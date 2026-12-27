"""ZIP product bundle (T5, spec S2): PDF + stock images + printable bonuses.

Stdlib ``zipfile`` (ZIP_DEFLATED) — no new dependencies. Structure:

- ``producto.pdf`` — the image-embedded product PDF,
- ``imagenes/<section-slug>.jpg`` — every embedded stock image (sanitized slug),
- ``bonuses/<type>.pdf`` — each rendered printable bonus,
- ``README.txt`` — what the bundle contains, the stock-credit line with the
  photographers used and the image banks named, and the note that images are stock.

One fetch per query is shared between the PDF render and the ``imagenes/``
files, so the embedded and shipped images are byte-identical. Stock image
failures degrade gracefully (see ``app.services.stock_images``): the bundle
still ships the PDF, bonuses, and README.
"""

from __future__ import annotations

import io
import logging
import re
import unicodedata
import zipfile

from app.services import stock_images
from app.services.bonus_builder import BONUS_TYPES, render_bonus
from app.services.product_builder import build_product_pdf, resolve_media_plan

logger = logging.getLogger(__name__)

_BONUS_DISPLAY_NAMES = {
    "weekly_planner": "Planificador semanal",
    "checklist": "Checklist",
}


def _slugify(text: str) -> str:
    """Normalize a section title to an ASCII, filename-safe slug."""
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", normalized).strip("-").lower()
    return slug or "imagen"


def _readme_text(photographer_credits: list[str], sources: list[str], has_images: bool, bonus_names: list[str]) -> str:
    """Plain-text README: bundle contents, stock note, and stock-credit line."""
    lines = [
        "Este ZIP contiene el producto digital terminado:",
        "",
        "- producto.pdf: el producto principal.",
    ]
    if has_images:
        lines.append("- imagenes/: imágenes de stock incluidas en el producto.")
    if bonus_names:
        lines.append("- bonuses/: bonuses imprimibles (" + ", ".join(bonus_names) + ").")
    lines.append("")
    bank_names = ", ".join(sources) if sources else "Pexels/Pixabay"
    lines.append(
        f"Las imágenes son de banco de imágenes ({bank_names} — uso comercial permitido)."
    )
    if photographer_credits:
        lines.append("Fotos de: " + ", ".join(photographer_credits) + ".")
    else:
        lines.append("No se incluyeron imágenes de stock en este paquete.")
    lines.append("")
    return "\n".join(lines)


def build_product_bundle(artifact: dict, image_fetcher=None) -> bytes:
    """Build the product ZIP bundle and return its bytes.

    ``image_fetcher`` is injectable for tests (callable ``query -> dict|None``);
    the default delegates to ``stock_images.fetch_image``. Each unique query is
    fetched at most once and shared between the PDF render and the shipped
    ``imagenes/`` files.
    """
    if image_fetcher is None:
        image_fetcher = stock_images.fetch_image

    cache: dict[str, dict | None] = {}

    def fetch_once(query: str):
        if query not in cache:
            try:
                cache[query] = image_fetcher(query)
            except Exception:
                logger.warning("Stock image fetch failed for %r", query, exc_info=True)
                cache[query] = None
        return cache[query]

    pdf_bytes = build_product_pdf(artifact, image_fetcher=fetch_once)

    # Images: one entry per resolved media-plan entry with a fetchable image.
    image_entries: list[tuple[str, bytes]] = []
    credits: list[str] = []
    sources: list[str] = []
    used_slugs: set[str] = set()
    for entry in resolve_media_plan(artifact):
        image = fetch_once(entry["image_query"])
        if not isinstance(image, dict) or not image.get("bytes"):
            continue
        slug = _slugify(entry["section_title"])
        base_slug = slug
        suffix = 2
        while slug in used_slugs:
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        used_slugs.add(slug)
        image_entries.append((f"imagenes/{slug}.jpg", image["bytes"]))
        photographer = str(image.get("photographer") or "").strip()
        if photographer and photographer not in credits:
            credits.append(photographer)
        source = str(image.get("source") or "").strip()
        if source and source not in sources:
            sources.append(source)

    # Bonuses: requested types only, unknown types ignored, deduplicated.
    spec = artifact.get("spec") or {}
    bonus_plan = spec.get("bonus_plan")
    bonus_entries: list[tuple[str, bytes]] = []
    bonus_names: list[str] = []
    seen_types: set[str] = set()
    if isinstance(bonus_plan, list):
        for bonus_type in bonus_plan:
            if bonus_type not in BONUS_TYPES or bonus_type in seen_types:
                continue
            seen_types.add(bonus_type)
            rendered = render_bonus(bonus_type, artifact)
            if rendered:
                bonus_entries.append((f"bonuses/{bonus_type}.pdf", rendered))
                bonus_names.append(_BONUS_DISPLAY_NAMES.get(bonus_type, str(bonus_type)))

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("producto.pdf", pdf_bytes)
        for name, data in image_entries + bonus_entries:
            archive.writestr(name, data)
        archive.writestr("README.txt", _readme_text(credits, sources, bool(image_entries), bonus_names))
    return buffer.getvalue()