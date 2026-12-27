"""Tests for the printable bonus renderer (T4, spec S3).

Bonuses are derived only from real artifact content (section titles and
numbered recipe headings). PDF validity is asserted on the header and on the
decoded page content streams (reportlab writes them ASCII85+Flate encoded).
"""

import base64
import re
import zlib

from app.services.bonus_builder import (
    BONUS_TYPES,
    derive_content_titles,
    planner_rows,
    render_bonus,
)

ARTIFACT = {
    "spec": {"title": "Recetario vegano semanal"},
    "content": [
        {
            "title": "Desayunos",
            "body": "--- ## R-01. Huevos revueltos\n\n## R-02. Tostadas\n\ntexto de cuerpo\n",
        },
        {
            "title": "Cenas",
            "body": "## Notas finales\n\nsolo prosa sin recetas\n",
        },
    ],
    "metadata": {},
}


def _pdf_content_text(pdf: bytes) -> str:
    """Decode the PDF page content streams (ASCII85+Flate) to readable text."""
    chunks: list[bytes] = []
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        raw = match.group(1).strip()
        if raw.endswith(b"~>"):
            raw = raw[:-2]
        for decode in (
            lambda data: zlib.decompress(base64.a85decode(data)),
            lambda data: zlib.decompress(data),
            lambda data: data,
        ):
            try:
                chunks.append(decode(raw))
                break
            except Exception:
                continue
    return b"".join(chunks).decode("latin-1", "replace")


def _count_pages(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page[^s]", pdf))


class TestDeriveContentTitles:
    def test_derives_section_titles_and_recipe_headings(self):
        assert derive_content_titles(ARTIFACT) == [
            "Desayunos",
            "R-01. Huevos revueltos",
            "R-02. Tostadas",
            "Cenas",
        ]

    def test_non_recipe_headings_are_ignored(self):
        titles = derive_content_titles(ARTIFACT)
        assert not any("Notas finales" in title for title in titles)

    def test_deduplicates_preserving_first_occurrence(self):
        artifact = {
            "content": [
                {"title": "Desayunos", "body": "## R-01. Huevos\n"},
                {"title": "Desayunos", "body": "## R-01. Huevos\n## R-02. Tostadas\n"},
            ]
        }
        assert derive_content_titles(artifact) == ["Desayunos", "R-01. Huevos", "R-02. Tostadas"]


class TestPlannerRows:
    def test_seven_weekday_rows_titles_fill_in_order_remainder_empty(self):
        rows = planner_rows(["A", "B", "C"])
        assert [day for day, _ in rows] == [
            "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo",
        ]
        assert [cell for _, cell in rows] == ["A", "B", "C", "", "", "", ""]

    def test_more_titles_than_days_use_first_seven(self):
        rows = planner_rows([f"T{i}" for i in range(10)])
        assert [cell for _, cell in rows] == [f"T{i}" for i in range(7)]


class TestRenderBonus:
    def test_weekly_planner_renders_valid_single_page_pdf(self):
        pdf = render_bonus("weekly_planner", ARTIFACT)
        assert pdf is not None
        assert pdf.startswith(b"%PDF-")
        assert _count_pages(pdf) == 1
        text = _pdf_content_text(pdf)
        assert "Planificador semanal" in text
        assert "Lunes" in text
        assert "Desayunos" in text

    def test_checklist_renders_valid_single_page_pdf(self):
        pdf = render_bonus("checklist", ARTIFACT)
        assert pdf is not None
        assert pdf.startswith(b"%PDF-")
        assert _count_pages(pdf) == 1
        text = _pdf_content_text(pdf)
        assert "Checklist" in text
        assert "R-01. Huevos revueltos" in text

    def test_unknown_type_returns_none(self):
        assert render_bonus("recipe_card", ARTIFACT) is None
        assert render_bonus("", ARTIFACT) is None
        assert render_bonus(None, ARTIFACT) is None

    def test_bonus_types_are_planner_and_checklist(self):
        assert set(BONUS_TYPES) == {"weekly_planner", "checklist"}

    def test_empty_content_returns_none_for_both_types(self):
        assert render_bonus("weekly_planner", {"spec": {}, "content": [], "metadata": {}}) is None
        assert render_bonus("checklist", {"spec": {}, "content": [], "metadata": {}}) is None

    def test_content_without_titles_returns_none(self):
        artifact = {"content": [{"title": "", "body": "sin encabezados ni recetas"}]}
        assert render_bonus("weekly_planner", artifact) is None
        assert render_bonus("checklist", artifact) is None