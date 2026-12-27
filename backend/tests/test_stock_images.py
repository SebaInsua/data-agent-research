"""Tests for the stock image client (Pexels/Pixabay providers, T2, specs S1/S4).

httpx is fully mocked — no network access is ever made. Cache files live in
pytest's ``tmp_path`` (system temp directory), never in the repository.
"""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import app.services.stock_images as stock_images

API_KEY = "test-pexels-key"
IMAGE_BYTES = b"\xff\xd8\xff\xe0jpeg-placeholder-bytes"

SEARCH_URL = "https://api.pexels.com/v1/search"
SEARCH_PAYLOAD = {
    "photos": [
        {
            "src": {
                "large2x": "https://images.pexels.com/photos/1/large2x.jpeg",
                "large": "https://images.pexels.com/photos/1/large.jpeg",
            },
            "photographer": "Ana Perez",
            "photographer_url": "https://www.pexels.com/@ana-perez",
            "width": 1260,
            "height": 750,
        }
    ]
}

PIXABAY_API_KEY = "test-pixabay-key"
PIXABAY_SEARCH_URL = "https://pixabay.com/api/"
PIXABAY_SEARCH_PAYLOAD = {
    "total": 1,
    "totalHits": 1,
    "hits": [
        {
            "id": 123,
            "pageURL": "https://pixabay.com/photos/vegan-bowl-123/",
            "webformatURL": "https://pixabay.com/get/vegan-bowl_640.jpg",
            "largeImageURL": "https://pixabay.com/get/vegan-bowl_1280.jpg",
            "user": "Ana Perez",
            "imageWidth": 640,
            "imageHeight": 425,
        }
    ],
}


class FakeResponse:
    """httpx.Response stand-in consumed by the mocked Client.get()."""

    def __init__(self, status_code=200, payload=None, content=b""):
        self.status_code = status_code
        self._payload = payload
        self.content = content

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        if self._payload is None:
            raise ValueError("no json payload")
        return self._payload


def _make_httpx_module(responses, get_side_effect=None):
    """Build an ``httpx`` module stand-in whose Client.get consumes responses."""
    client = MagicMock()
    # the module uses ``with httpx.Client(...) as client``: make the context
    # manager yield the configured client itself
    client.__enter__.return_value = client
    client.__exit__.return_value = False
    if get_side_effect is not None:
        client.get.side_effect = get_side_effect
    else:
        client.get.side_effect = list(responses)
    module = MagicMock()
    module.Client.return_value = client
    return module, client


class TestFetchImageSuccess:
    def test_success_returns_parsed_image_dict(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PEXELS_API_KEY", API_KEY)
        module, client = _make_httpx_module(
            [FakeResponse(payload=SEARCH_PAYLOAD), FakeResponse(content=IMAGE_BYTES)]
        )
        with patch.object(stock_images, "httpx", module):
            result = stock_images.fetch_image("desayuno vegano", cache_dir=tmp_path)
        assert result == {
            "bytes": IMAGE_BYTES,
            "photographer": "Ana Perez",
            "photographer_url": "https://www.pexels.com/@ana-perez",
            "width": 1260,
            "height": 750,
            "source": "Pexels",
        }
        # the search request follows the documented contract
        args, kwargs = client.get.call_args_list[0]
        assert args[0] == SEARCH_URL
        assert kwargs["headers"]["Authorization"] == API_KEY
        assert kwargs["params"]["query"] == "desayuno vegano"
        assert kwargs["params"]["per_page"] == 1
        assert kwargs["params"]["orientation"] == "landscape"
        # the image download uses photos[0].src.large2x
        assert client.get.call_args_list[1][0][0] == SEARCH_PAYLOAD["photos"][0]["src"]["large2x"]

    def test_falls_back_to_large_when_large2x_missing(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PEXELS_API_KEY", API_KEY)
        payload = json.loads(json.dumps(SEARCH_PAYLOAD))
        del payload["photos"][0]["src"]["large2x"]
        module, client = _make_httpx_module(
            [FakeResponse(payload=payload), FakeResponse(content=IMAGE_BYTES)]
        )
        with patch.object(stock_images, "httpx", module):
            result = stock_images.fetch_image("cena", cache_dir=tmp_path)
        assert result["bytes"] == IMAGE_BYTES
        assert client.get.call_args_list[1][0][0] == payload["photos"][0]["src"]["large"]

    def test_cache_stores_image_file_and_metadata(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PEXELS_API_KEY", API_KEY)
        module, _client = _make_httpx_module(
            [FakeResponse(payload=SEARCH_PAYLOAD), FakeResponse(content=IMAGE_BYTES)]
        )
        with patch.object(stock_images, "httpx", module):
            stock_images.fetch_image("almuerzo", cache_dir=tmp_path)
        files = sorted(p.name for p in tmp_path.iterdir())
        assert len(files) == 2
        meta_files = [p for p in tmp_path.iterdir() if p.suffix == ".json"]
        assert len(meta_files) == 1
        meta = json.loads(meta_files[0].read_text(encoding="utf-8"))
        assert meta["photographer"] == "Ana Perez"
        image_files = [p for p in tmp_path.iterdir() if p.suffix != ".json"]
        assert len(image_files) == 1
        assert image_files[0].read_bytes() == IMAGE_BYTES


class TestFetchImageDegradation:
    def test_missing_api_key_returns_none_without_http(self, monkeypatch, tmp_path):
        monkeypatch.delenv("PEXELS_API_KEY", raising=False)
        monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
        monkeypatch.setattr(
            "app.core.config.get_settings",
            lambda: SimpleNamespace(PEXELS_API_KEY=None, PIXABAY_API_KEY=None),
        )
        module, _client = _make_httpx_module([])
        with patch.object(stock_images, "httpx", module):
            assert stock_images.fetch_image("cualquiera", cache_dir=tmp_path) is None
        module.Client.assert_not_called()

    def test_http_error_returns_none(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PEXELS_API_KEY", API_KEY)
        module, _client = _make_httpx_module([FakeResponse(status_code=500)])
        with patch.object(stock_images, "httpx", module):
            assert stock_images.fetch_image("desayuno", cache_dir=tmp_path) is None

    def test_network_error_returns_none(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PEXELS_API_KEY", API_KEY)
        module, _client = _make_httpx_module([], get_side_effect=ConnectionError("network down"))
        with patch.object(stock_images, "httpx", module):
            assert stock_images.fetch_image("desayuno", cache_dir=tmp_path) is None

    def test_empty_results_return_none(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PEXELS_API_KEY", API_KEY)
        module, _client = _make_httpx_module([FakeResponse(payload={"photos": []})])
        with patch.object(stock_images, "httpx", module):
            assert stock_images.fetch_image("desayuno", cache_dir=tmp_path) is None


class TestFetchImageCache:
    def test_cache_hit_avoids_second_http_call(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PEXELS_API_KEY", API_KEY)
        module, client = _make_httpx_module(
            [FakeResponse(payload=SEARCH_PAYLOAD), FakeResponse(content=IMAGE_BYTES)]
        )
        with patch.object(stock_images, "httpx", module):
            first = stock_images.fetch_image("desayuno", cache_dir=tmp_path)
            second = stock_images.fetch_image("desayuno", cache_dir=tmp_path)
        assert first == second
        assert first["bytes"] == IMAGE_BYTES
        # only the first call performed HTTP work (search + download)
        assert module.Client.call_count == 1
        assert client.get.call_count == 2

    def test_corrupted_cache_is_refetched(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PEXELS_API_KEY", API_KEY)
        responses = [
            FakeResponse(payload=SEARCH_PAYLOAD),
            FakeResponse(content=IMAGE_BYTES),
            FakeResponse(payload=SEARCH_PAYLOAD),
            FakeResponse(content=IMAGE_BYTES),
        ]
        module, client = _make_httpx_module(responses)
        with patch.object(stock_images, "httpx", module):
            first = stock_images.fetch_image("desayuno", cache_dir=tmp_path)
            image_files = [p for p in tmp_path.iterdir() if p.suffix != ".json"]
            image_files[0].unlink()  # corrupt the cache: metadata without image
            second = stock_images.fetch_image("desayuno", cache_dir=tmp_path)
        assert first == second
        assert module.Client.call_count == 2
        assert client.get.call_count == 4


class TestPixabayProvider:
    """Pixabay is the fallback provider when no Pexels key is set."""

    def test_success_returns_parsed_image_dict(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PIXABAY_API_KEY", PIXABAY_API_KEY)
        monkeypatch.delenv("PEXELS_API_KEY", raising=False)
        module, client = _make_httpx_module(
            [FakeResponse(payload=PIXABAY_SEARCH_PAYLOAD), FakeResponse(content=IMAGE_BYTES)]
        )
        with patch.object(stock_images, "httpx", module):
            result = stock_images.fetch_image("desayuno vegano", cache_dir=tmp_path)
        assert result == {
            "bytes": IMAGE_BYTES,
            "photographer": "Ana Perez",
            "photographer_url": "https://pixabay.com/photos/vegan-bowl-123/",
            "width": 640,
            "height": 425,
            "source": "Pixabay",
        }
        args, kwargs = client.get.call_args_list[0]
        assert args[0] == PIXABAY_SEARCH_URL
        assert kwargs["params"]["key"] == PIXABAY_API_KEY
        assert kwargs["params"]["q"] == "desayuno vegano"
        assert kwargs["params"]["image_type"] == "photo"
        assert kwargs["params"]["per_page"] == 3  # Pixabay rejects per_page=1
        assert kwargs["params"]["safesearch"] == "true"
        # the image download uses hits[0].webformatURL
        assert client.get.call_args_list[1][0][0] == PIXABAY_SEARCH_PAYLOAD["hits"][0]["webformatURL"]

    def test_falls_back_to_large_image_url_when_webformat_missing(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PIXABAY_API_KEY", PIXABAY_API_KEY)
        monkeypatch.delenv("PEXELS_API_KEY", raising=False)
        payload = json.loads(json.dumps(PIXABAY_SEARCH_PAYLOAD))
        del payload["hits"][0]["webformatURL"]
        module, client = _make_httpx_module(
            [FakeResponse(payload=payload), FakeResponse(content=IMAGE_BYTES)]
        )
        with patch.object(stock_images, "httpx", module):
            result = stock_images.fetch_image("cena", cache_dir=tmp_path)
        assert result["bytes"] == IMAGE_BYTES
        assert client.get.call_args_list[1][0][0] == payload["hits"][0]["largeImageURL"]

    def test_http_error_returns_none(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PIXABAY_API_KEY", PIXABAY_API_KEY)
        monkeypatch.delenv("PEXELS_API_KEY", raising=False)
        module, _client = _make_httpx_module([FakeResponse(status_code=500)])
        with patch.object(stock_images, "httpx", module):
            assert stock_images.fetch_image("desayuno", cache_dir=tmp_path) is None

    def test_empty_hits_return_none(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PIXABAY_API_KEY", PIXABAY_API_KEY)
        monkeypatch.delenv("PEXELS_API_KEY", raising=False)
        module, _client = _make_httpx_module([FakeResponse(payload={"hits": []})])
        with patch.object(stock_images, "httpx", module):
            assert stock_images.fetch_image("desayuno", cache_dir=tmp_path) is None

    def test_key_from_env_file_settings_is_used(self, monkeypatch, tmp_path):
        """Keys in backend/.env (no process env) resolve through Settings."""
        monkeypatch.delenv("PEXELS_API_KEY", raising=False)
        monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
        monkeypatch.setattr(
            "app.core.config.get_settings",
            lambda: SimpleNamespace(PEXELS_API_KEY=None, PIXABAY_API_KEY="dotenv-key"),
        )
        module, client = _make_httpx_module(
            [FakeResponse(payload=PIXABAY_SEARCH_PAYLOAD), FakeResponse(content=IMAGE_BYTES)]
        )
        with patch.object(stock_images, "httpx", module):
            result = stock_images.fetch_image("cena", cache_dir=tmp_path)
        assert result["source"] == "Pixabay"
        args, kwargs = client.get.call_args_list[0]
        assert kwargs["params"]["key"] == "dotenv-key"


class TestProviderSelection:
    def test_pexels_preferred_when_both_keys_set(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PEXELS_API_KEY", API_KEY)
        monkeypatch.setenv("PIXABAY_API_KEY", PIXABAY_API_KEY)
        module, client = _make_httpx_module(
            [FakeResponse(payload=SEARCH_PAYLOAD), FakeResponse(content=IMAGE_BYTES)]
        )
        with patch.object(stock_images, "httpx", module):
            result = stock_images.fetch_image("desayuno", cache_dir=tmp_path)
        assert result["source"] == "Pexels"
        args, kwargs = client.get.call_args_list[0]
        assert args[0] == SEARCH_URL
        assert kwargs["headers"]["Authorization"] == API_KEY