"""Tests for the ZIP product bundle (T5, spec S2).

Structure: ``producto.pdf``, ``imagenes/<slug>.jpg``, ``bonuses/<type>.pdf`` and
``README.txt``, packed with stdlib zipfile (ZIP_DEFLATED). The fake image
fetcher returns a real JPEG (PIL) so the PDF embed and the shipped files are
byte-comparable; no network access.
"""

import io
import zipfile

from PIL import Image as PILImage


from app.services.product_bundle import build_product_bundle


def _jpeg_bytes(width=120, height=80, color=(46, 125, 50)) -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", (width, height), color).save(buffer, "JPEG")
    return buffer.getvalue()


IMAGE = {
    "bytes": _jpeg_bytes(),
    "photographer": "Ana Perez",
    "photographer_url": "https://www.pexels.com/@ana-perez",
    "width": 120,
    "height": 80,
    "source": "Pexels",
}


def _make_fetcher():
    calls: list[str] = []

    def fetcher(query: str):
        calls.append(query)
        return dict(IMAGE)

    return fetcher, calls


ARTIFACT = {
    "spec": {
        "title": "Recetario vegano semanal",
        "media_plan": [
            {"section": "Desayunos", "image_query": "vegano desayuno", "needed": True},
            {"section": "Cenas rapidas", "image_query": "cena vegana", "needed": True},
            {"section": "Seccion Inexistente", "image_query": "no existe", "needed": True},
            {"section": "Bienvenida", "image_query": "cocina", "needed": False},
        ],
        "bonus_plan": ["weekly_planner", "checklist", "tipo_desconocido"],
    },
    "content": [
        {"title": "Bienvenida", "body": "intro del producto"},
        {"title": "Desayunos", "body": "## R-01. Huevos revueltos\n\n cuerpo"},
        {"title": "Cenas rapidas", "body": "## R-02. Tostadas\n\n cuerpo"},
    ],
    "metadata": {},
}


class TestProductBundle:
    def test_zip_contains_expected_entries(self):
        fetcher, _calls = _make_fetcher()
        bundle = build_product_bundle(ARTIFACT, image_fetcher=fetcher)
        assert bundle[:4] in (b"PK\x03\x04", b"PK\x05\x06")
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            names = set(archive.namelist())
        assert names == {
            "producto.pdf",
            "README.txt",
            "imagenes/desayunos.jpg",
            "imagenes/cenas-rapidas.jpg",
            "bonuses/weekly_planner.pdf",
            "bonuses/checklist.pdf",
        }
        # unmatched section and non-needed section ship nothing; unknown bonus ignored
        assert not any("no-existe" in name for name in names)
        assert not any("bienvenida" in name for name in names)
        assert not any("tipo_desconocido" in name for name in names)

    def test_embedded_and_shipped_images_are_consistent_one_fetch_per_query(self):
        fetcher, calls = _make_fetcher()
        bundle = build_product_bundle(ARTIFACT, image_fetcher=fetcher)
        assert calls == ["vegano desayuno", "cena vegana"]
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            assert archive.read("imagenes/desayunos.jpg") == IMAGE["bytes"]
            assert archive.read("imagenes/cenas-rapidas.jpg") == IMAGE["bytes"]
            pdf = archive.read("producto.pdf")
        assert pdf.startswith(b"%PDF-")
        assert len(pdf) > 1000

    def test_same_query_fetched_once_for_multiple_sections(self):
        fetcher, calls = _make_fetcher()
        artifact = {
            "spec": {
                "title": "Producto",
                "media_plan": [
                    {"section": "Uno", "image_query": "comida vegana", "needed": True},
                    {"section": "Dos", "image_query": "comida vegana", "needed": True},
                ],
            },
            "content": [
                {"title": "Uno", "body": "cuerpo"},
                {"title": "Dos", "body": "cuerpo"},
            ],
            "metadata": {},
        }
        bundle = build_product_bundle(artifact, image_fetcher=fetcher)
        assert calls == ["comida vegana"]
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            names = set(archive.namelist())
        assert "imagenes/uno.jpg" in names
        assert "imagenes/dos.jpg" in names

    def test_pdf_and_bonuses_in_bundle_are_valid_pdfs(self):
        fetcher, _calls = _make_fetcher()
        bundle = build_product_bundle(ARTIFACT, image_fetcher=fetcher)
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            assert archive.read("producto.pdf").startswith(b"%PDF-")
            assert archive.read("bonuses/weekly_planner.pdf").startswith(b"%PDF-")
            assert archive.read("bonuses/checklist.pdf").startswith(b"%PDF-")

    def test_readme_mentions_stock_images_and_credit(self):
        fetcher, _calls = _make_fetcher()
        bundle = build_product_bundle(ARTIFACT, image_fetcher=fetcher)
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            readme = archive.read("README.txt").decode("utf-8")
        assert "Pexels" in readme
        assert "Ana Perez" in readme
        assert "stock" in readme
        assert "producto.pdf" in readme

    def test_no_plans_yields_minimal_valid_bundle(self):
        fetcher, calls = _make_fetcher()
        artifact = {
            "spec": {"title": "Recetario vegano semanal"},
            "content": [{"title": "Bienvenida", "body": "intro"}],
            "metadata": {},
        }
        bundle = build_product_bundle(artifact, image_fetcher=fetcher)
        assert calls == []  # no media plan -> no fetches, no network
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            names = set(archive.namelist())
            assert names == {"producto.pdf", "README.txt"}
            assert archive.read("producto.pdf").startswith(b"%PDF-")
            readme = archive.read("README.txt").decode("utf-8")
        assert "stock" in readme

    def test_fetch_failure_degrades_to_minimal_bundle(self):
        def failing_fetcher(query):
            raise RuntimeError("network down")

        bundle = build_product_bundle(ARTIFACT, image_fetcher=failing_fetcher)
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            names = set(archive.namelist())
        # bonuses still render from content; images degrade away
        assert "producto.pdf" in names
        assert "README.txt" in names
        assert "bonuses/weekly_planner.pdf" in names
        assert not any(name.startswith("imagenes/") for name in names)