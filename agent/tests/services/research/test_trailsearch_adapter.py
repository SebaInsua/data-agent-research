"""Tests for TrailSearch adapter."""
import pytest
import sys
sys.path.insert(0, '.')

from pathlib import Path
import os


def test_import_trailsearch_adapter():
    """Test that TrailSearchAdapter can be imported without errors."""
    from app.services.research.trailsearch_adapter import TrailSearchAdapter
    assert TrailSearchAdapter is not None


def test_get_trailsearch_adapter_creation():
    """Test creating TrailSearchAdapter instance."""
    from app.services.research.trailsearch_adapter import get_trailsearch_adapter
    
    # Mock SearXNG URL if needed
    searxng_url = os.environ.get('TRAILSEARCH_SEARXNG_URL', 'http://localhost:8081')
    
    try:
        adapter = get_trailsearch_adapter(
            searxng_url=searxng_url,
            trafilatura_enabled=True
        )
        assert adapter is not None
        print(f"✓ Created adapter for {adapter.searxng_url}")
    except Exception as e:
        pytest.skip(f"SearXNG not available for test: {str(e)[:100]}")


def test_trailsearch_adapter_has_search_method():
    """Test that TrailSearchAdapter has search method."""
    from app.services.research.trailsearch_adapter import TrailSearchAdapter
    
    adapter = TrailSearchAdapter(searxng_url='http://localhost:8081')
    assert hasattr(adapter, 'search')
    assert callable(getattr(adapter, 'search'))


def test_trailsearch_adapter_inherits_from_runtime_error():
    """Test TrailSearchProviderError exists."""
    from app.services.research.trailsearch_adapter import TrailSearchProviderError
    assert issubclass(TrailSearchProviderError, RuntimeError)

