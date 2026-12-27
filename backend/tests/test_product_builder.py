"""Tests for the product_builder PDF service (T2/T4, specs S1/S2/S4).

Strategy: unit-test the pure pieces (inline markdown, block flowables, story
structure, honest content note) and verify ``build_product_pdf`` emits a valid
PDF for a representative artifact and for a minimal/empty one. No PDF text
extractor is added; content correctness is asserted on the story flowables.
"""

import io

from PIL import Image as PILImage
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.platypus import HRFlowable, PageBreak, Paragraph, Spacer, Table
from reportlab.platypus import Image as PlatypusImage
from reportlab.platypus.tableofcontents import TableOfContents

from app.services.product_builder import (
    build_product_pdf,
    build_product_story,
    markdown_to_flowables,
    md_inline,
    _styles,
)


ARTIFACT = {
    "spec": {
        "title": "Recetario vegano semanal",
        "product_type": "guia_pdf",
        "value_prop": "Recetario vegano semanal con 25 recetas para personas que cocinan en casa.",
        "format": "pdf",
        "first_version": "25 recetas",
        "audience": "personas que cocinan en casa",
        "tone": None,
        "success_criteria": ["La primera version contiene las 25 unidades prometidas."],
    },
    "content": [
        {
            "title": "Bienvenida",
            "body": "## R-01. Huevos revueltos\n\n**Preparación**: 10 minutos.\n\n- 2 huevos\n- sal\n",
        },
        {
            "title": "Desayunos",
            "body": "### Sub-sección\n\nTexto de prueba con *énfasis*.\n",
        },
    ],
    "metadata": {"generated_sections": 2, "declared_recipe_count": 1, "promised_recipe_count": 25},
    "warnings": ["el contenido declara 1 recetas numeradas; el brief promete 25"],
}


def _paragraph_texts(story) -> list[str]:
    texts: list[str] = []

    def walk(items):
        for flowable in items:
            if isinstance(flowable, Paragraph):
                texts.append(flowable.text)
            elif isinstance(flowable, Table):
                for row in getattr(flowable, "_cellvalues", []) or []:
                    for cell in row:
                        if isinstance(cell, Paragraph):
                            texts.append(cell.text)

    walk(story)
    return texts


def _count_pages(pdf: bytes) -> int:
    import re

    return len(re.findall(rb"/Type\s*/Page[^s]", pdf))


class TestMdInline:
    def test_escapes_special_chars_and_converts_bold_italic(self):
        assert md_inline("a & b <c> **negrita** *it*") == "a &amp; b &lt;c&gt; <b>negrita</b> <i>it</i>"

    def test_plain_text_only_escaped(self):
        assert md_inline("sin marcas") == "sin marcas"


class TestMarkdownToFlowables:
    def test_heading_with_leading_dashes_is_detected(self):
        styles = _styles()
        flowables = markdown_to_flowables("--- ## R-01. Huevos revueltos", styles)
        assert len(flowables) == 1
        para = flowables[0]
        assert isinstance(para, Paragraph)
        assert para.toc_entry == (1, "R-01. Huevos revueltos")

    def test_heading_levels_map_to_toc_entries(self):
        styles = _styles()
        flowables = markdown_to_flowables("# Título\n## Sub\n### Profundo", styles)
        assert flowables[0].toc_entry == (0, "Título")
        assert flowables[1].toc_entry == (1, "Sub")
        assert not hasattr(flowables[2], "toc_entry")

    def test_bullet_and_ordered_lists(self):
        styles = _styles()
        flowables = markdown_to_flowables("- a\n- b\n\n1. x\n2. y", styles)
        bullets = [f for f in flowables if getattr(f, "bulletText", None) == "•"]
        assert len(bullets) == 2
        ordered = [f.text for f in flowables if isinstance(f, Paragraph) and f.text.startswith(("1.", "2."))]
        assert ordered == ["1. x", "2. y"]

    def test_horizontal_rule(self):
        styles = _styles()
        flowables = markdown_to_flowables("---", styles)
        assert any(isinstance(f, HRFlowable) for f in flowables)

    def test_consecutive_lines_merge_into_one_paragraph(self):
        styles = _styles()
        flowables = markdown_to_flowables("línea uno\nlínea dos", styles)
        assert len(flowables) == 1
        assert flowables[0].text == "línea uno línea dos"


class TestBuildProductStory:
    def test_story_contains_cover_toc_sections_and_ficha(self):
        story, toc = build_product_story(ARTIFACT)
        assert isinstance(toc, TableOfContents)
        texts = _paragraph_texts(story)
        assert any("Recetario vegano semanal" in t for t in texts)  # cover + ficha title
        assert any(t == "Índice" for t in texts)
        assert any(t == "Ficha técnica" for t in texts)
        # each content section registers a level-0 TOC entry via its title heading
        section_entries = [
            f.toc_entry for f in story if isinstance(f, Paragraph) and getattr(f, "toc_entry", None)
        ]
        assert (0, "Bienvenida") in section_entries
        assert (0, "Desayunos") in section_entries

    def test_cover_joins_list_value_prop_instead_of_raw_repr(self):
        # value_prop may arrive as a list; the cover must render the joined text,
        # never the raw Python list repr (['...']).
        artifact = {
            "spec": {**ARTIFACT["spec"], "value_prop": ["Calidad y soporte primero."]},
            "content": [],
            "metadata": {},
        }
        story, _ = build_product_story(artifact)
        texts = _paragraph_texts(story)
        assert "Calidad y soporte primero." in texts  # joined text on cover + ficha
        assert not any(t.lstrip().startswith("[") for t in texts)  # no raw list repr

    def test_body_heading_equal_to_section_title_is_deduped(self):
        # A section body that opens with a heading equal to the section title must
        # not duplicate it visually or in the TOC (the builder renders the title).
        artifact = {
            "spec": ARTIFACT["spec"],
            "content": [{"title": "Introducción", "body": "## Introducción\n\nTexto de apertura.\n"}],
            "metadata": {},
        }
        story, _ = build_product_story(artifact)
        texts = _paragraph_texts(story)
        assert texts.count("Introducción") == 1  # visible heading not duplicated
        entries = [
            f.toc_entry for f in story if isinstance(f, Paragraph) and getattr(f, "toc_entry", None)
        ]
        assert entries.count((0, "Introducción")) == 1  # section title still indexed
        assert entries.count((1, "Introducción")) == 0  # no stray duplicate TOC entry

    def test_honest_note_present_when_declared_below_promised(self):
        story, _ = build_product_story(ARTIFACT)
        texts = _paragraph_texts(story)
        assert any("declara 1 recetas" in t and "promete 25" in t for t in texts)

    def test_honest_note_absent_when_counts_match(self):
        artifact = {
            "spec": {"title": "X", "first_version": "3 recetas"},
            "content": [{"title": "S", "body": "cuerpo"}],
            "metadata": {"declared_recipe_count": 3, "promised_recipe_count": 3},
        }
        story, _ = build_product_story(artifact)
        texts = _paragraph_texts(story)
        assert not any("Nota de contenido" in t for t in texts)


class TestBuildProductPdf:
    def test_returns_valid_pdf_for_representative_artifact(self):
        pdf = build_product_pdf(ARTIFACT)
        assert pdf.startswith(b"%PDF-")
        assert len(pdf) > 1000
        # cover + indice + 2 sections + ficha => at least 4 pages
        assert _count_pages(pdf) >= 4

    def test_returns_valid_pdf_for_minimal_artifact(self):
        pdf = build_product_pdf({"spec": {"title": "Mínimo"}, "content": [], "metadata": {}})
        assert pdf.startswith(b"%PDF-")
        assert len(pdf) > 500

    def test_empty_artifact_does_not_raise(self):
        pdf = build_product_pdf({})
        assert pdf.startswith(b"%PDF-")


def _fake_image_bytes() -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", (120, 80), (46, 125, 50)).save(buffer, "JPEG")
    return buffer.getvalue()


class TestProductImageEmbedding:
    """T3 (spec S1/S4): stock images embedded via the injectable image fetcher."""

    IMAGE_ARTIFACT = {
        "spec": {
            "title": "Recetario vegano",
            "media_plan": [
                {"section": "Desayunos", "image_query": "vegano desayuno", "needed": True},
                # unmatched section title (no such section) -> skipped silently
                {"section": "Desayuno", "image_query": "otra query", "needed": True},
                # not needed -> skipped, never fetched
                {"section": "Bienvenida", "image_query": "cocina", "needed": False},
            ],
        },
        "content": [
            {"title": "Bienvenida", "body": "intro del producto"},
            {"title": "Desayunos", "body": "## R-01. Huevos revueltos\n\n cuerpo"},
        ],
        "metadata": {},
    }

    @staticmethod
    def _fetcher(calls, image=None):
        def fetch(query):
            calls.append(query)
            return image if image is not None else {
                "bytes": _fake_image_bytes(),
                "photographer": "Ana Perez",
                "photographer_url": "https://www.pexels.com/@ana-perez",
                "width": 120,
                "height": 80,
                "source": "Pexels",
            }

        return fetch

    def test_matched_needed_section_embeds_image_after_heading_with_credit(self):
        calls: list[str] = []
        story, _toc = build_product_story(
            self.IMAGE_ARTIFACT, image_fetcher=self._fetcher(calls)
        )
        heading_indexes = [
            i for i, f in enumerate(story)
            if isinstance(f, Paragraph) and getattr(f, "toc_entry", None) == (0, "Desayunos")
        ]
        assert len(heading_indexes) == 1
        after = story[heading_indexes[0] + 1]
        assert isinstance(after, PlatypusImage)
        # fitted within 16.6cm x 9cm, aspect ratio preserved
        width, height = after.wrap(1000, 1000)
        assert width <= 16.6 * 28.3465 + 0.5
        assert height <= 9 * 28.3465 + 0.5
        assert abs((width / height) - (120 / 80)) < 0.01
        # muted caption line with photographer credit right after the image
        caption = story[heading_indexes[0] + 2]
        assert isinstance(caption, Paragraph)
        assert "Ana Perez" in caption.text
        assert "Pexels" in caption.text
        assert calls == ["vegano desayuno"]

    def test_unmatched_and_not_needed_entries_are_skipped_silently(self):
        calls: list[str] = []
        story, _toc = build_product_story(
            self.IMAGE_ARTIFACT, image_fetcher=self._fetcher(calls)
        )
        images = [f for f in story if isinstance(f, PlatypusImage)]
        assert len(images) == 1  # only the matched needed section
        assert calls == ["vegano desayuno"]  # unmatched/non-needed never fetched

    def test_without_media_plan_fetcher_never_called_and_output_unchanged(self):
        calls: list[str] = []
        story_with, _ = build_product_story(ARTIFACT, image_fetcher=self._fetcher(calls))
        story_default, _ = build_product_story(ARTIFACT)
        assert calls == []
        assert [type(f) for f in story_with] == [type(f) for f in story_default]
        assert _paragraph_texts(story_with) == _paragraph_texts(story_default)

    def test_pdf_with_media_plan_builds_valid_pdf(self):
        calls: list[str] = []
        pdf = build_product_pdf(
            self.IMAGE_ARTIFACT, image_fetcher=self._fetcher(calls)
        )
        assert pdf.startswith(b"%PDF-")
        assert len(pdf) > 1000
        assert calls == ["vegano desayuno"]

    def test_fetch_failure_degrades_gracefully(self):
        def failing_fetcher(query):
            raise RuntimeError("network down")

        story, _toc = build_product_story(self.IMAGE_ARTIFACT, image_fetcher=failing_fetcher)
        assert not any(isinstance(f, PlatypusImage) for f in story)
        pdf = build_product_pdf(self.IMAGE_ARTIFACT, image_fetcher=failing_fetcher)
        assert pdf.startswith(b"%PDF-")


class TestMarkdownTables:
    """T11 (spec S6): markdown pipe tables render as real reportlab tables."""

    def test_pipe_table_renders_as_reportlab_table(self):
        styles = _styles()
        body = (
            "| Receta | Tiempo |\n"
            "| --- | --- |\n"
            "| Huevos revueltos | 10 min |\n"
            "| Tostadas | 5 min |"
        )
        flowables = markdown_to_flowables(body, styles)
        assert len(flowables) == 1
        table = flowables[0]
        assert isinstance(table, Table)
        texts = _paragraph_texts([table])
        assert texts == ["Receta", "Tiempo", "Huevos revueltos", "10 min", "Tostadas", "5 min"]

    def test_alignment_separator_controls_cell_alignment(self):
        styles = _styles()
        body = "| Izq | Centro | Der |\n|:---|:---:|---:|\n| a | b | c |"
        flowables = markdown_to_flowables(body, styles)
        assert isinstance(flowables[0], Table)
        body_row = flowables[0]._cellvalues[1]  # first body row (header is bold style)
        alignments = [cell.style.alignment for cell in body_row]
        assert alignments == [TA_LEFT, TA_CENTER, TA_RIGHT]

    def test_cell_formatting_is_stripped(self):
        styles = _styles()
        body = "| **Grasa** | *sal* | `code` |\n|---|---|---|\n| a | b | c |"
        flowables = markdown_to_flowables(body, styles)
        assert isinstance(flowables[0], Table)
        texts = _paragraph_texts([flowables[0]])
        assert "Grasa" in texts and "sal" in texts and "code" in texts
        assert not any("*" in t or "`" in t for t in texts)

    def test_table_between_prose_paragraphs_keeps_order(self):
        styles = _styles()
        body = "Intro:\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\nOutro"
        flowables = markdown_to_flowables(body, styles)
        assert [type(f) for f in flowables] == [Paragraph, Table, Paragraph]
        assert flowables[0].text == "Intro:"
        assert flowables[2].text == "Outro"

    def test_table_without_blank_line_after_prose_is_still_detected(self):
        styles = _styles()
        body = "texto\n| A | B |\n| --- | --- |\n| 1 | 2 |"
        flowables = markdown_to_flowables(body, styles)
        assert [type(f) for f in flowables] == [Paragraph, Table]
        assert flowables[0].text == "texto"

    def test_malformed_table_degrades_to_prose(self):
        styles = _styles()
        # second line is not a valid separator -> current prose behavior
        body = "| a | b |\nc | d |"
        flowables = markdown_to_flowables(body, styles)
        assert not any(isinstance(f, Table) for f in flowables)
        assert len(flowables) == 1
        assert flowables[0].text == "| a | b | c | d |"

    def test_separator_like_hr_without_pipes_stays_horizontal_rule(self):
        styles = _styles()
        flowables = markdown_to_flowables("a|b\n---", styles)
        assert not any(isinstance(f, Table) for f in flowables)
        assert any(isinstance(f, HRFlowable) for f in flowables)

    def test_ragged_rows_do_not_crash_and_are_padded(self):
        styles = _styles()
        body = "| A | B | C |\n|---|---|---|\n| 1 | 2 |\n| 3 |"
        flowables = markdown_to_flowables(body, styles)
        assert isinstance(flowables[0], Table)
        rows = flowables[0]._cellvalues
        assert len(rows) == 3  # header + two body rows

    def test_pdf_with_table_builds_valid_pdf(self):
        artifact = {
            "spec": {"title": "T", "format": "pdf"},
            "content": [{"title": "S", "body": "| a | b |\n|---|---|\n| 1 | 2 |"}],
            "metadata": {},
        }
        pdf = build_product_pdf(artifact)
        assert pdf.startswith(b"%PDF-")
        assert len(pdf) > 500


class TestCommercialCleanliness:
    """T12 (spec S6): internal planning info must not reach the commercial PDF."""

    def test_cover_drops_first_version_meta_but_keeps_format(self):
        artifact = {
            "spec": {"title": "X", "first_version": "BORRADOR-INTERNO-9", "format": "pdf"},
            "content": [],
            "metadata": {},
        }
        story, _toc = build_product_story(artifact)
        # scope the check to the cover page (up to the first PageBreak); the
        # ficha legitimately keeps a «Primera versión» row per T12's exact scope
        first_break = next(idx for idx, f in enumerate(story) if isinstance(f, PageBreak))
        cover_texts = _paragraph_texts(story[:first_break])
        assert not any("BORRADOR-INTERNO-9" in t for t in cover_texts)
        assert any(t == "PDF" for t in cover_texts)  # FORMAT kept

    def test_ficha_drops_success_criteria(self):
        story, _toc = build_product_story(ARTIFACT)
        texts = _paragraph_texts(story)
        assert not any("Criterios de éxito" in t for t in texts)
        assert not any("25 unidades prometidas" in t for t in texts)

    def test_ficha_keeps_other_rows(self):
        story, _toc = build_product_story(ARTIFACT)
        texts = _paragraph_texts(story)
        assert any("Primera versión" in t for t in texts)
        assert any("Audiencia" in t for t in texts)
        assert any("Propuesta de valor" in t for t in texts)