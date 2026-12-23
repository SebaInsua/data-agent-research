"""Tests for the product_builder PDF service (T2/T4, specs S1/S2/S4).

Strategy: unit-test the pure pieces (inline markdown, block flowables, story
structure, honest content note) and verify ``build_product_pdf`` emits a valid
PDF for a representative artifact and for a minimal/empty one. No PDF text
extractor is added; content correctness is asserted on the story flowables.
"""

from reportlab.platypus import HRFlowable, PageBreak, Paragraph, Spacer, Table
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