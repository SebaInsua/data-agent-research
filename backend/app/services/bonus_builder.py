"""Printable bonuses for the product bundle (T4, spec S3).

Pure reportlab rendering — no system dependencies, matching the product
builder's constraints. Honesty (S1/S4): bonuses are derived only from the real
artifact content (section titles and numbered recipe headings); nothing is
fabricated. Unknown bonus types, or artifacts with nothing to derive from,
return ``None``.

Bonus types v1: ``weekly_planner`` (one A4 page, Lunes..Domingo table) and
``checklist`` (one A4 page, checkbox-style list). ``recipe_card`` is deferred.
"""

from __future__ import annotations

import io
import re

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.product_builder import md_inline

BONUS_TYPES = ("weekly_planner", "checklist")

_WEEKDAYS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")

# Ballot box: reportlab renders it through its ZapfDingbats notdef fallback
# (its own square-list bullet glyph), so no system font dependency is needed.
_CHECK_BOX = "\u2610"

# Markdown heading patterns mirrored from product_builder (the executor may
# prefix recipe headers with "--- ").
_HEADING_RE = re.compile(r"^(?:-{3}\s*)?(#{1,6})\s+(.*)$")
_RECIPE_HEADING_RE = re.compile(r"^(?:-{3}\s*)?#{1,6}\s+R-\d+\b", re.IGNORECASE)

_INK = colors.HexColor("#111827")
_LIGHT = colors.HexColor("#d1d5db")


def derive_content_titles(artifact: dict) -> list[str]:
    """Section titles + numbered recipe headings found in the artifact content.

    Order: per section, its title first, then the recipe headings in its body
    (``R-<number>` headings only; other headings are ignored). Deduplicated,
    preserving first occurrence.
    """
    titles: list[str] = []
    seen: set[str] = set()

    def add(text: str) -> None:
        text = text.strip()
        if text and text not in seen:
            seen.add(text)
            titles.append(text)

    for section in (artifact or {}).get("content") or []:
        section = section or {}
        add(str(section.get("title") or ""))
        for line in str(section.get("body") or "").split("\n"):
            line = line.strip()
            heading = _HEADING_RE.match(line)
            if heading and _RECIPE_HEADING_RE.match(line):
                add(heading.group(2).strip())
    return titles


def planner_rows(titles: list[str]) -> list[tuple[str, str]]:
    """Seven Lunes..Domingo rows; titles fill cells in order, remainder empty."""
    return [
        (day, titles[index] if index < len(titles) else "")
        for index, day in enumerate(_WEEKDAYS)
    ]


def _styles() -> dict:
    return {
        "bonus_title": ParagraphStyle(
            "bonus_title", fontName="Helvetica-Bold", fontSize=20, leading=26,
            textColor=_INK, spaceAfter=12,
        ),
        "item": ParagraphStyle(
            "bonus_item", fontName="Helvetica", fontSize=11, leading=16,
            textColor=_INK, spaceAfter=7,
        ),
    }


def _render_weekly_planner(titles: list[str]) -> bytes:
    """One A4 page: 'Planificador semanal' + a Lunes..Domingo table."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=1.8 * cm,
        title="Planificador semanal",
        author="Data Agent Executor",
    )
    story: list = [Paragraph("Planificador semanal", _styles()["bonus_title"]), Spacer(1, 0.3 * cm)]
    data = [["Día", "Planificación"]] + [
        [day, md_inline(cell)] for day, cell in planner_rows(titles)
    ]
    table = Table(data, colWidths=[3.5 * cm, 13.5 * cm], repeatRows=1)
    table.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 10),
        ("FONT", (0, 1), (0, -1), "Helvetica-Bold", 10),
        ("FONT", (1, 1), (1, -1), "Helvetica", 10.5),
        ("GRID", (0, 0), (-1, -1), 0.5, _LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(table)
    doc.build(story)
    return buffer.getvalue()


def _render_checklist(titles: list[str]) -> bytes:
    """One A4 page: 'Checklist' + a checkbox-style (☐) list of derived titles."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=1.8 * cm,
        title="Checklist",
        author="Data Agent Executor",
    )
    styles = _styles()
    story: list = [Paragraph("Checklist", styles["bonus_title"])]
    for title in titles:
        story.append(Paragraph(f"{_CHECK_BOX} {md_inline(title)}", styles["item"]))
    doc.build(story)
    return buffer.getvalue()


def render_bonus(bonus_type: str, artifact: dict) -> bytes | None:
    """Render one printable bonus PDF, or None for unknown types / no content.

    ``bonus_type`` must be a key of ``BONUS_TYPES``; derivation uses only the
    real artifact content, so artifacts with no section/recipe titles yield
    None instead of fabricated filler.
    """
    if bonus_type not in BONUS_TYPES:
        return None
    titles = derive_content_titles(artifact)
    if not titles:
        return None
    if bonus_type == "weekly_planner":
        return _render_weekly_planner(titles)
    return _render_checklist(titles)