"""Tests for the product PDF download route (T3, spec S3).

Mirrors test_executor_job_routes.py: single FastAPI app without lifespan, jwt stub
injected via patch.dict at import time, dependency_overrides for authenticated-owner
cases, real auth for missing/invalid tokens. Covers 401 (no creds / invalid token),
404 (job missing / not owned), 409 (no current version / no artifact / no product
content), 500 (render failure), and 200 (PDF attachment with slug filename).
"""

import sys
from types import ModuleType
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _job_row(job_id, conversation_id, version=None):
    now = datetime.now(timezone.utc)
    return {
        "id": job_id,
        "conversation_id": conversation_id,
        "request_json": {},
        "status": "review_required",
        "current_version": version,
        "created_at": now,
        "updated_at": now,
    }


_UNSET = object()


def _artifact_row(job_id, version=1, product_jsonb=_UNSET):
    now = datetime.now(timezone.utc)
    if product_jsonb is _UNSET:
        product_jsonb = {
            "spec": {"title": "Recetario vegano semanal", "format": "pdf"},
            "content": [{"title": "Bienvenida", "body": "## R-01. Huevos\n\ncuerpo"}],
            "metadata": {"declared_recipe_count": 1, "promised_recipe_count": 25},
        }
    return {
        "id": uuid4(),
        "job_id": job_id,
        "attempt_id": uuid4(),
        "version": version,
        "schema_version": "1.0",
        "report_status": "completed_with_warnings",
        "product_jsonb": product_jsonb,
        "content_digest": "a" * 64,
        "created_at": now,
    }


@pytest.fixture(scope="session")
def jwt_stub():
    class InvalidTokenError(Exception):
        pass

    class JwtStub:
        @staticmethod
        def decode(token: str, secret: str = "test-secret", algorithms: list = None) -> dict:
            if token == "invalid_token":
                raise InvalidTokenError("Token inválido")
            return {"sub": str(uuid4())}

        @staticmethod
        def encode(payload: dict, secret: str, algorithm: str) -> str:
            return f"encoded_{payload.get('sub', 'unknown')}"

    jwt_module = ModuleType("jwt")
    jwt_module.decode = JwtStub.decode
    jwt_module.encode = JwtStub.encode
    jwt_module.exceptions = ModuleType("jwt.exceptions")
    jwt_module.exceptions.InvalidTokenError = InvalidTokenError
    return jwt_module


@pytest.fixture(scope="session", autouse=True)
def import_with_jwt(jwt_stub):
    patcher = patch.dict(sys.modules, {"jwt": jwt_stub, "jwt.exceptions": jwt_stub.exceptions})
    patcher.start()
    from app.api.routes import executor_jobs

    app = FastAPI()
    app.state.db_pool = MagicMock()
    app.include_router(executor_jobs.router)
    yield app, executor_jobs
    patcher.stop()


@pytest.fixture
def client(import_with_jwt):
    app, _ = import_with_jwt
    return TestClient(app)


@pytest.fixture
def mock_current_user():
    return {"id": uuid4(), "email": "test@example.com", "created_at": datetime.now(timezone.utc)}


@pytest.fixture
def mock_db_pool():
    return MagicMock()


def _override_user(client, user):
    from app.api import dependencies

    client.app.dependency_overrides[dependencies.get_current_user] = lambda: user


class TestProductRouteAuth:
    def test_denies_without_credentials(self, client, import_with_jwt):
        app, _ = import_with_jwt
        app.dependency_overrides.clear()
        response = client.get(f"/executor-jobs/{uuid4()}/product")
        assert response.status_code == 401

    def test_denies_invalid_token(self, client, import_with_jwt):
        app, _ = import_with_jwt
        app.dependency_overrides.clear()
        response = client.get(
            f"/executor-jobs/{uuid4()}/product",
            headers={"Authorization": "Bearer invalid_token"},
        )
        assert response.status_code == 401


class TestProductRouteOwnership:
    def test_job_not_found_returns_404(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=None):
                response = client.get(f"/executor-jobs/{uuid4()}/product")
            assert response.status_code == 404
        finally:
            client.app.dependency_overrides.clear()

    def test_conversation_not_owned_returns_404(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value=None):
                response = client.get(f"/executor-jobs/{job_id}/product")
            assert response.status_code == 404
        finally:
            client.app.dependency_overrides.clear()


class TestProductRouteBusinessRules:
    def test_no_artifact_version_returns_409(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        """Job with no artifact rows at all -> 409 (freshness: the route keys off the
        latest artifact version, not the job pointer)."""
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), None)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=None):
                response = client.get(f"/executor-jobs/{job_id}/product")
            assert response.status_code == 409
        finally:
            client.app.dependency_overrides.clear()

    def test_missing_artifact_returns_409(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=None):
                response = client.get(f"/executor-jobs/{job_id}/product")
            assert response.status_code == 409
        finally:
            client.app.dependency_overrides.clear()

    def test_artifact_without_product_content_returns_409(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version",
                              return_value=_artifact_row(job_id, product_jsonb=None)):
                response = client.get(f"/executor-jobs/{job_id}/product")
            assert response.status_code == 409
        finally:
            client.app.dependency_overrides.clear()


class TestProductRouteRender:
    def test_render_failure_returns_500(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=_artifact_row(job_id)), \
                 patch.object(executor_jobs, "build_product_pdf", side_effect=RuntimeError("boom")):
                response = client.get(f"/executor-jobs/{job_id}/product")
            assert response.status_code == 500
        finally:
            client.app.dependency_overrides.clear()

    def test_success_returns_pdf_attachment(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=_artifact_row(job_id)):
                response = client.get(f"/executor-jobs/{job_id}/product")
            assert response.status_code == 200, response.text
            assert response.headers["content-type"] == "application/pdf"
            assert response.content.startswith(b"%PDF-")
            disposition = response.headers.get("content-disposition", "")
            assert "attachment" in disposition
            assert "recetario-vegano-semanal.pdf" in disposition
        finally:
            client.app.dependency_overrides.clear()

    def test_product_jsonb_as_json_string_is_parsed(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        import json

        product_str = json.dumps({
            "spec": {"title": "Producto JSON string"},
            "content": [],
            "metadata": {},
        })
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version",
                              return_value=_artifact_row(job_id, product_jsonb=product_str)):
                response = client.get(f"/executor-jobs/{job_id}/product")
            assert response.status_code == 200, response.text
            assert response.content.startswith(b"%PDF-")
            assert "producto-json-string.pdf" in response.headers.get("content-disposition", "")
        finally:
            client.app.dependency_overrides.clear()


# --- T5 (spec S2): product-bundle ZIP download route -------------------------

import io
import zipfile


class TestProductBundleRouteAuth:
    def test_denies_without_credentials(self, client, import_with_jwt):
        app, _ = import_with_jwt
        app.dependency_overrides.clear()
        response = client.get(f"/executor-jobs/{uuid4()}/product-bundle")
        assert response.status_code == 401


class TestProductBundleRouteOwnership:
    def test_job_not_found_returns_404(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=None):
                response = client.get(f"/executor-jobs/{uuid4()}/product-bundle")
            assert response.status_code == 404
        finally:
            client.app.dependency_overrides.clear()

    def test_conversation_not_owned_returns_404(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value=None):
                response = client.get(f"/executor-jobs/{job_id}/product-bundle")
            assert response.status_code == 404
        finally:
            client.app.dependency_overrides.clear()


class TestProductBundleRouteBusinessRules:
    def test_no_artifact_version_returns_409(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), None)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=None):
                response = client.get(f"/executor-jobs/{job_id}/product-bundle")
            assert response.status_code == 409
        finally:
            client.app.dependency_overrides.clear()

    def test_artifact_without_product_content_returns_409(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version",
                              return_value=_artifact_row(job_id, product_jsonb=None)):
                response = client.get(f"/executor-jobs/{job_id}/product-bundle")
            assert response.status_code == 409
        finally:
            client.app.dependency_overrides.clear()

    def test_build_failure_returns_500(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=_artifact_row(job_id)), \
                 patch.object(executor_jobs, "build_product_bundle", side_effect=RuntimeError("boom")):
                response = client.get(f"/executor-jobs/{job_id}/product-bundle")
            assert response.status_code == 500
        finally:
            client.app.dependency_overrides.clear()

    def test_success_returns_zip_attachment(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=_artifact_row(job_id)):
                response = client.get(f"/executor-jobs/{job_id}/product-bundle")
            assert response.status_code == 200, response.text
            assert response.headers["content-type"] == "application/zip"
            assert response.content.startswith(b"PK")
            disposition = response.headers.get("content-disposition", "")
            assert "attachment" in disposition
            assert "recetario-vegano-semanal-bundle.zip" in disposition
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                names = set(archive.namelist())
            assert "producto.pdf" in names
            assert "README.txt" in names
        finally:
            client.app.dependency_overrides.clear()


# --- S5/T8 (spec S5): bundle file preview routes -----------------------------


def _crafted_bundle_zip() -> bytes:
    """Deterministic bundle bytes with one file of each previewable kind."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("producto.pdf", b"%PDF-1.4 preview")
        archive.writestr("imagenes/plato.jpg", b"\xff\xd8\xff\xfe preview jpeg")
        archive.writestr("bonuses/checklist.pdf", b"%PDF-1.4 bonus")
        archive.writestr("README.txt", "paquete de prueba")
    return buffer.getvalue()


class TestProductBundleFilesRouteAuth:
    def test_denies_without_credentials(self, client, import_with_jwt):
        app, _ = import_with_jwt
        app.dependency_overrides.clear()
        response = client.get(f"/executor-jobs/{uuid4()}/product-bundle-files")
        assert response.status_code == 401


class TestProductBundleFilesRouteOwnership:
    def test_job_not_found_returns_404(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=None):
                response = client.get(f"/executor-jobs/{uuid4()}/product-bundle-files")
            assert response.status_code == 404
        finally:
            client.app.dependency_overrides.clear()


class TestProductBundleFilesRouteBusinessRules:
    def test_no_artifact_returns_409(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), None)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=None):
                response = client.get(f"/executor-jobs/{job_id}/product-bundle-files")
            assert response.status_code == 409
        finally:
            client.app.dependency_overrides.clear()

    def test_success_lists_files_with_kinds(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=_artifact_row(job_id)), \
                 patch.object(executor_jobs, "build_product_bundle", return_value=_crafted_bundle_zip()):
                response = client.get(f"/executor-jobs/{job_id}/product-bundle-files")
            assert response.status_code == 200, response.text
            by_path = {entry["path"]: entry for entry in response.json()["files"]}
            assert by_path["producto.pdf"]["kind"] == "pdf"
            assert by_path["imagenes/plato.jpg"]["kind"] == "image"
            assert by_path["bonuses/checklist.pdf"]["kind"] == "pdf"
            assert by_path["README.txt"]["kind"] == "text"
            assert by_path["README.txt"]["size"] == len("paquete de prueba")
        finally:
            client.app.dependency_overrides.clear()


class TestProductBundleFileRoute:
    def _request_bundle_file(self, client, executor_jobs, mock_db_pool, mock_current_user, job_id, path):
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), 1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=_artifact_row(job_id)), \
                 patch.object(executor_jobs, "build_product_bundle", return_value=_crafted_bundle_zip()):
                return client.get(f"/executor-jobs/{job_id}/product-bundle-file?path={path}")
        finally:
            client.app.dependency_overrides.clear()

    def test_denies_without_credentials(self, client, import_with_jwt):
        app, _ = import_with_jwt
        app.dependency_overrides.clear()
        response = client.get(f"/executor-jobs/{uuid4()}/product-bundle-file?path=producto.pdf")
        assert response.status_code == 401

    def test_unknown_path_returns_404(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        response = self._request_bundle_file(client, executor_jobs, mock_db_pool, mock_current_user, uuid4(), "imagenes/nope.jpg")
        assert response.status_code == 404

    def test_pdf_served_inline(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        response = self._request_bundle_file(client, executor_jobs, mock_db_pool, mock_current_user, uuid4(), "producto.pdf")
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/pdf"
        assert response.content.startswith(b"%PDF-")
        assert "inline" in response.headers.get("content-disposition", "")

    def test_image_served_inline(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        response = self._request_bundle_file(client, executor_jobs, mock_db_pool, mock_current_user, uuid4(), "imagenes/plato.jpg")
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "image/jpeg"

    def test_readme_text_served_inline(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs = import_with_jwt
        response = self._request_bundle_file(client, executor_jobs, mock_db_pool, mock_current_user, uuid4(), "README.txt")
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/plain")
        assert response.content.decode("utf-8") == "paquete de prueba"