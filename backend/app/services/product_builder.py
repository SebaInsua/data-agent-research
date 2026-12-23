"""Build a sellable PDF product from an executor artifact (``product_jsonb``).

Rendering is pure-Python (reportlab): no system dependencies. WeasyPrint was
rejected because it needs Pango/GLib DLLs on Windows (its import fails with
``libgobject`` error 0x7e on this host).

The artifact is the dict produced by the executor agent:
``{spec, errors, content, metadata, warnings, provenance}``. The PDF contains,
in order:

1. a cover page (title + value proposition),
2. a table of contents with page numbers (``multiBuild`` two-pass),
3. the body sections, rendered from each section's markdown body,
4. a closing ``ficha tecnica`` (spec sheet).

Honesty (S4): the builder renders the real artifact content and never
fabricates. When the executor flagged a content gap (a declared recipe count
below the promised count), the ficha surfaces it as an explicit note instead of
hiding it.
"""

from __future__ import annotations

import io
import logging
import re
import unicodedata

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

from app.services import stock_images

logger = logging.getLogger(__name__)

INK = colors.HexColor("#111827")
MUTED = colors.HexColor("#6b7280")
ACCENT = colors.HexColor("#14532d")
LIGHT = colors.HexColor("#d1d5db")

_BODY_FONT = "Times-Roman"
_HEAD_FONT = "Helvetica-Bold"

# Markdown block patterns. Recipe headers in executor artifacts may carry a
# leading "--- " (e.g. "--- ## R-01. Name"), so the heading regex tolerates it.
_HEADING_RE = re.compile(r"^(?:-{3}\s*)?(#{1,6})\s+(.*)$")
_HR_RE = re.compile(r"^\s*-{3,}\s*$")
_BULLET_RE = re.compile(r"^\s*[-*]\s+(.*)$")
_ORDERED_RE = re.compile(r"^\s*(\d{1,3})[.)]\s+(.*)$")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_ITALIC_RE = re.compile(r"\*(?!\s)(.+?)(?<!\s)\*")

# Stock image fit bounds (contract v1): embedded images fit within this box,
# preserving aspect ratio.
_MAX_IMAGE_WIDTH_CM = 16.6
_MAX_IMAGE_HEIGHT_CM = 9.0


def _escape(text: str) -> str:
    """Escape XML-special characters for reportlab ``Paragraph`` markup."""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def md_inline(text: str) -> str:
    """Escape special chars and convert ``**bold`` / ``*italic*`` to reportlab markup."""
    text = _escape(text)
    text = _BOLD_RE.sub(r"<b>\1</b>", text)
    text = _ITALIC_RE.sub(r"<i>\1</i>", text)
    return text


def _styles() -> dict:
    s: dict[str, ParagraphStyle] = {}
    s["body"] = ParagraphStyle(
        "body", fontName=_BODY_FONT, fontSize=10.5, leading=15,
        textColor=INK, alignment=TA_JUSTIFY, spaceAfter=6,
    )
    s["bullet"] = ParagraphStyle(
        "bullet", parent=s["body"], leftIndent=14, bulletIndent=4, spaceAfter=3,
    )
    s["h1"] = ParagraphStyle(
        "h1", fontName=_HEAD_FONT, fontSize=15, leading=19,
        textColor=INK, spaceBefore=6, spaceAfter=8,
    )
    s["h2"] = ParagraphStyle(
        "h2", fontName=_HEAD_FONT, fontSize=12, leading=15,
        textColor=INK, spaceBefore=12, spaceAfter=5,
    )
    s["h3"] = ParagraphStyle(
        "h3", fontName=_HEAD_FONT, fontSize=10.5, leading=13,
        textColor=INK, spaceBefore=8, spaceAfter=4,
    )
    s["cover_title"] = ParagraphStyle(
        "cover_title", fontName=_HEAD_FONT, fontSize=30, leading=36,
        textColor=INK, alignment=TA_LEFT,
    )
    s["cover_subtitle"] = ParagraphStyle(
        "cover_subtitle", fontName="Helvetica", fontSize=12.5, leading=18,
        textColor=MUTED, alignment=TA_LEFT,
    )
    s["cover_meta"] = ParagraphStyle(
        "cover_meta", fontName="Helvetica", fontSize=10, leading=14, textColor=MUTED,
    )
    s["ficha_label"] = ParagraphStyle(
        "ficha_label", fontName=_HEAD_FONT, fontSize=9.5, leading=13, textColor=ACCENT,
    )
    s["ficha_value"] = ParagraphStyle(
        "ficha_value", fontName=_BODY_FONT, fontSize=10.5, leading=14, textColor=INK,
    )
    s["toc0"] = ParagraphStyle(
        "toc0", fontName=_HEAD_FONT, fontSize=10, leading=14, textColor=INK, spaceBefore=4,
    )
    s["toc1"] = ParagraphStyle(
        "toc1", fontName=_BODY_FONT, fontSize=9.5, leading=13, textColor=INK, leftIndent=16,
    )
    s["caption"] = ParagraphStyle(
        "caption", fontName="Helvetica", fontSize=8, leading=11,
        textColor=MUTED, spaceBefore=3, spaceAfter=8,
    )
    return s


def _heading(raw_text: str, md_level: int, styles: dict) -> Paragraph:
    """Render a markdown heading; ``#``/``##`` also register a TOC entry."""
    display = md_inline(raw_text)
    if md_level == 1:
        para = Paragraph(display, styles["h1"])
        para.toc_entry = (0, _escape(raw_text))
    elif md_level == 2:
        para = Paragraph(display, styles["h2"])
        para.toc_entry = (1, _escape(raw_text))
    else:
        para = Paragraph(display, styles["h3"])
    return para


def markdown_to_flowables(body: str, styles: dict) -> list:
    """Convert a markdown section body into reportlab flowables.

    Handles headings (``#``..``######``, tolerating a leading ``---``), horizontal
    rules, bullet/ordered lists, bold/italic inline markup, and prose paragraphs.
    """
    flowables: list = []
    lines = (body or "").split("\n")
    i, n = 0, len(lines)
    while i < n:
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if _HR_RE.match(line):
            flowables.append(HRFlowable(
                width="100%", thickness=0.5, color=LIGHT, spaceBefore=6, spaceAfter=6,
            ))
            i += 1
            continue
        heading = _HEADING_RE.match(line)
        if heading:
            flowables.append(_heading(heading.group(2).strip(), len(heading.group(1)), styles))
            i += 1
            continue
        if _BULLET_RE.match(line) or _ORDERED_RE.match(line):
            while i < n:
                item = lines[i].strip()
                bullet = _BULLET_RE.match(item)
                ordered = _ORDERED_RE.match(item)
                if bullet:
                    flowables.append(Paragraph(md_inline(bullet.group(1)), styles["bullet"], bulletText="•"))
                    i += 1
                elif ordered:
                    flowables.append(Paragraph(f"{ordered.group(1)}. {md_inline(ordered.group(2))}", styles["body"]))
                    i += 1
                else:
                    break
            continue
        paragraph: list[str] = []
        while i < n:
            item = lines[i].strip()
            if (
                not item
                or _HEADING_RE.match(item)
                or _HR_RE.match(item)
                or _BULLET_RE.match(item)
                or _ORDERED_RE.match(item)
            ):
                break
            paragraph.append(item)
            i += 1
        if paragraph:
            flowables.append(Paragraph(" ".join(md_inline(part) for part in paragraph), styles["body"]))
    return flowables


def _section_title(title: str, styles: dict) -> Paragraph:
    para = Paragraph(md_inline(title), styles["h1"])
    para.toc_entry = (0, _escape(title))
    return para


def _cover_flowables(spec: dict, styles: dict) -> list:
    title = str(spec.get("title") or "Producto digital").strip()
    flowables: list = [
        Spacer(1, 5.5 * cm),
        Paragraph(md_inline(title), styles["cover_title"]),
        Spacer(1, 0.4 * cm),
        HRFlowable(width="32%", thickness=1.4, color=ACCENT, hAlign="LEFT"),
        Spacer(1, 0.7 * cm),
    ]
    value_prop = spec.get("value_prop")
    if value_prop:
        flowables.append(Paragraph(md_inline(str(value_prop)), styles["cover_subtitle"]))
    bits = []
    first_version = str(spec.get("first_version") or "").strip()
    fmt = str(spec.get("format") or "").strip()
    if first_version:
        bits.append(_escape(first_version))
    if fmt:
        bits.append(_escape(fmt.upper()))
    if bits:
        flowables.append(Spacer(1, 0.4 * cm))
        flowables.append(Paragraph(" · ".join(bits), styles["cover_meta"]))
    return flowables


def _ficha_flowables(spec: dict, metadata: dict, styles: dict) -> list:
    flowables: list = [Paragraph("Ficha técnica", styles["h1"])]
    rows: list[tuple[str, object]] = []

    def add(label: str, value: object) -> None:
        if value is None:
            return
        if isinstance(value, str) and not value.strip():
            return
        if isinstance(value, (list, tuple)):
            value = "; ".join(str(item) for item in value)
        rows.append((label, value))

    add("Título", spec.get("title"))
    add("Tipo de producto", spec.get("product_type"))
    add("Formato", spec.get("format"))
    add("Primera versión", spec.get("first_version"))
    add("Audiencia", spec.get("audience"))
    add("Tono", spec.get("tone"))
    add("Propuesta de valor", spec.get("value_prop"))
    add("Criterios de éxito", spec.get("success_criteria"))

    declared = metadata.get("declared_recipe_count")
    promised = metadata.get("promised_recipe_count")
    if declared and promised and int(declared) < int(promised):
        rows.append((
            "Nota de contenido",
            f"El material generado declara {declared} recetas numeradas; el brief promete {promised}.",
        ))

    if not rows:
        return flowables
    data = [
        [Paragraph(_escape(label), styles["ficha_label"]), Paragraph(md_inline(str(value)), styles["ficha_value"])]
        for label, value in rows
    ]
    table = Table(data, colWidths=[4.2 * cm, 11.6 * cm])
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("LINEBELOW", (0, 0), (-1, -2), 0.4, LIGHT),
    ]))
    flowables.append(Spacer(1, 0.3 * cm))
    flowables.append(table)
    return flowables


def build_product_story(artifact: dict, image_fetcher=None) -> tuple[list, TableOfContents]:
    """Build the reportlab story (cover, TOC, body sections, ficha) plus the TOC.

    When ``spec.media_plan`` resolves to images (contract v1), a stock image
    fitted within 16.6cm x 9cm plus a muted photographer-credit caption are
    embedded after the matching section heading. ``image_fetcher`` is
    injectable for tests; the default delegates to ``stock_images.fetch_image``
    and is only used when the artifact carries a resolvable media plan, so
    artifacts without one render exactly as before.
    """
    spec = artifact.get("spec") or {}
    content = artifact.get("content") or []
    metadata = artifact.get("metadata") or {}
    styles = _styles()

    toc = TableOfContents()
    toc.levelStyles = [styles["toc0"], styles["toc1"]]
    toc.dotsMinLevel = 1

    section_images = _resolve_section_images(artifact, image_fetcher)

    story: list = []
    story.extend(_cover_flowables(spec, styles))
    story.append(PageBreak())
    story.append(Paragraph("Índice", styles["h1"]))
    story.append(toc)
    story.append(PageBreak())
    for index, section in enumerate(content):
        if index > 0:
            story.append(PageBreak())
        title = str(section.get("title") or "").strip()
        if title:
            story.append(_section_title(title, styles))
            image = section_images.get(_normalize_title(title))
            if image:
                story.extend(_stock_image_flowables(image, styles))
        story.extend(markdown_to_flowables(section.get("body") or "", styles))
    story.append(PageBreak())
    story.extend(_ficha_flowables(spec, metadata, styles))
    return story, toc


def _normalize_title(text) -> str:
    """Trim + case/accent-insensitive key for matching plan entries to sections."""
    decomposed = unicodedata.normalize("NFKD", str(text))
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return without_accents.strip().casefold()


def resolve_media_plan(artifact: dict) -> list[dict]:
    """Match ``spec.media_plan`` entries against real section titles (contract v1).

    Returns one entry per needed plan row whose section title matches a
    ``content`` section title (trim + case/accent-insensitive compare), as
    ``{"section_title": str, "image_query": str}``. Unmatched or non-needed
    entries are skipped silently.
    """
    spec = artifact.get("spec") or {}
    media_plan = spec.get("media_plan")
    if not isinstance(media_plan, list):
        return []
    titles_by_key: dict[str, str] = {}
    for section in artifact.get("content") or []:
        title = str((section or {}).get("title") or "").strip()
        if title:
            titles_by_key.setdefault(_normalize_title(title), title)
    resolved: list[dict] = []
    for entry in media_plan:
        if not isinstance(entry, dict) or not entry.get("needed"):
            continue
        query = str(entry.get("image_query") or "").strip()
        if not query:
            continue
        title = titles_by_key.get(_normalize_title(entry.get("section")))
        if title is None:
            continue
        resolved.append({"section_title": title, "image_query": query})
    return resolved


def _stock_image_flowables(image, styles: dict) -> list:
    """Image flowable (fit within 16.6cm x 9cm, aspect preserved) + credit caption.

    Returns an empty list when the image lacks usable bytes or dimensions.
    """
    if not isinstance(image, dict):
        return []
    data = image.get("bytes")
    if not data:
        return []
    try:
        width = float(image.get("width") or 0)
        height = float(image.get("height") or 0)
    except (TypeError, ValueError):
        return []
    if width <= 0 or height <= 0:
        return []
    max_width = _MAX_IMAGE_WIDTH_CM * cm
    max_height = _MAX_IMAGE_HEIGHT_CM * cm
    scale = min(max_width / width, max_height / height)
    flowables: list = [Image(io.BytesIO(data), width=width * scale, height=height * scale)]
    photographer = str(image.get("photographer") or "").strip()
    source = str(image.get("source") or "").strip()
    suffix = f" · {source}" if source else ""
    credit = f"Foto: {photographer}{suffix}" if photographer else f"Imagen de stock{suffix}"
    flowables.append(Paragraph(md_inline(credit), styles["caption"]))
    return flowables


def _resolve_section_images(artifact: dict, image_fetcher) -> dict:
    """Fetch images for the resolved media plan, keyed by normalized section title.

    Graceful degradation (feature doc): a fetcher failure or an unusable result
    yields no image for that section; the product builds without it.
    """
    resolved = resolve_media_plan(artifact)
    if not resolved:
        return {}
    if image_fetcher is None:
        image_fetcher = stock_images.fetch_image
    images: dict[str, dict] = {}
    for entry in resolved:
        query = entry["image_query"]
        try:
            image = image_fetcher(query)
        except Exception:
            logger.warning("Stock image fetch failed for %r", query, exc_info=True)
            image = None
        if isinstance(image, dict) and image.get("bytes"):
            images[_normalize_title(entry["section_title"])] = image
    return images


def _later_canvas(title: str):
    def _draw(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        if title:
            canvas.drawString(2.2 * cm, 1.3 * cm, title[:80])
        canvas.drawRightString(A4[0] - 2.2 * cm, 1.3 * cm, str(doc.page))
        canvas.restoreState()

    return _draw


class _ProductDocTemplate(SimpleDocTemplate):
    """SimpleDocTemplate that forwards TOC entries while drawing each flowable."""

    def afterFlowable(self, flowable) -> None:
        entry = getattr(flowable, "toc_entry", None)
        if entry is not None:
            level, text = entry
            self.notify("TOCEntry", (level, text, self.page, None))


def build_product_pdf(artifact: dict, image_fetcher=None) -> bytes:
    """Render the executor artifact into PDF bytes (cover, TOC, body, ficha).

    ``image_fetcher`` is injectable for tests; the default delegates to
    ``stock_images.fetch_image`` and is only used when the artifact carries a
    resolvable ``media_plan`` — artifacts without one render exactly as before.
    """
    spec = artifact.get("spec") or {}
    title = str(spec.get("title") or "").strip()
    story, _toc = build_product_story(artifact, image_fetcher=image_fetcher)
    buffer = io.BytesIO()
    doc = _ProductDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2.2 * cm,
        rightMargin=2.2 * cm,
        topMargin=2.4 * cm,
        bottomMargin=2.2 * cm,
        title=title,
        author="Data Agent Executor",
        onFirstPage=lambda canvas, doc: None,
        onLaterPages=_later_canvas(title),
    )
    doc.multiBuild(story)
    return buffer.getvalue()