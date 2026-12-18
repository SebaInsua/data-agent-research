"""Tests for ResearchJob schema validation - focused on initial request structure."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.research_job import ResearchJobInitialCreateRequest


def test_initial_create_request_accepts_all_required_fields():
    """Test that all required fields can be provided together."""
    request = ResearchJobInitialCreateRequest(
        conversation_id=uuid4(),
        market="finance",
        target_segment="retail_investors",
        objective="Analyze trends here and now",
        geography="US",
        language="en",
        max_results_per_query=10,
    )
    assert request.conversation_id is not None
    assert request.market == "finance"
    assert request.target_segment == "retail_investors"
    assert request.objective == "Analyze trends here and now"
    assert request.geography == "US"
    assert request.language == "en"
    assert request.max_results_per_query == 10


def test_initial_create_request_accepts_defaults_for_optional_fields():
    """Test that geography, language, max_results have proper defaults."""
    request = ResearchJobInitialCreateRequest(
        conversation_id=uuid4(),
        market="finance",
        target_segment="retail_investors",
        objective="Analyze trends here and now",
    )
    assert request.geography is None  # Optional, defaults to None
    assert request.language == "es"   # Default per Data Agent ResearchRequest


def test_initial_create_request_rejects_missing_conversation_id():
    """Test that conversation_id is required."""
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            market="finance",
            target_segment="retail_investors",
            objective="Analyze trends here and now",
        )
    assert "conversation_id" in str(exc_info.value).lower()


def test_initial_create_request_rejects_missing_market():
    """Test that market is required."""
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            target_segment="retail_investors",
            objective="Analyze trends here and now",
        )
    assert "market" in str(exc_info.value).lower()


def test_initial_create_request_rejects_missing_objective():
    """Test that objective is required."""
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment="retail_investors",
        )
    assert "objective" in str(exc_info.value).lower()


def test_initial_create_request_market_min_length_2():
    """RED: market must be at least 2 characters."""
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="x",
            target_segment="retail_investors",
            objective="Analyze trends here and now",
        )
    assert "string_too_short" in str(exc_info.value).lower()


def test_initial_create_request_market_max_length_200():
    """GREEN: market must be at most 200 characters."""
    long_market = "m" * 201
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market=long_market,
            target_segment="retail_investors",
            objective="Analyze trends here and now",
        )
    assert "string_too_long" in str(exc_info.value).lower()


def test_initial_create_request_objective_min_length_5():
    """RED: objective must be at least 5 characters."""
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment="retail_investors",
            objective="hi",  # Too short
        )
    assert "string_too_short" in str(exc_info.value).lower()


def test_initial_create_request_objective_max_length_1000():
    """GREEN: objective must be at most 1000 characters."""
    long_obj = "o" * 1001
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment="retail_investors",
            objective=long_obj,
        )
    assert "string_too_long" in str(exc_info.value).lower()


def test_initial_create_request_geography_optional():
    """GREEN: geography is optional."""
    request = ResearchJobInitialCreateRequest(
        conversation_id=uuid4(),
        market="finance",
        target_segment="retail_investors",
        objective="Analyze trends here and now",
    )
    assert request.geography is None


def test_initial_create_request_geography_max_length_120():
    """GREEN: geography max 120 chars if provided."""
    long_geo = "g" * 121
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment="retail_investors",
            objective="Analyze trends here and now",
            geography=long_geo,
        )
    assert "string_too_long" in str(exc_info.value).lower()


def test_initial_create_request_language_default_es():
    """GREEN: language defaults to 'es'."""
    request = ResearchJobInitialCreateRequest(
        conversation_id=uuid4(),
        market="finance",
        target_segment="retail_investors",
        objective="Analyze trends here and now",
    )
    assert request.language == "es"


def test_initial_create_request_max_results_default_5():
    """GREEN: max_results_per_query defaults to 5."""
    request = ResearchJobInitialCreateRequest(
        conversation_id=uuid4(),
        market="finance",
        target_segment="retail_investors",
        objective="Analyze trends here and now",
    )
    assert request.max_results_per_query == 5


def test_initial_create_request_max_results_min_1():
    """RED: max_results_per_query must be at least 1."""
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment="retail_investors",
            objective="Analyze trends here and now",
            max_results_per_query=0,
        )
    assert "greater_than_equal" in str(exc_info.value).lower()


def test_initial_create_request_max_results_max_10():
    """GREEN: max_results_per_query must be at most 10."""
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment="retail_investors",
            objective="Analyze trends here and now",
            max_results_per_query=11,
        )
    assert "less_than_equal" in str(exc_info.value).lower()


def test_initial_create_request_rejects_invalid_conversation_id_format():
    """RED: conversation_id must be a valid UUID."""
    with pytest.raises(ValidationError):
        ResearchJobInitialCreateRequest(
            conversation_id="not-a-uuid",
            market="finance",
            target_segment="retail_investors",
            objective="Analyze trends here and now",
        )


def test_initial_create_request_target_segment_min_length_2():
    """RED: target_segment must be at least 2 characters."""
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment="x",
            objective="Analyze trends here and now",
        )
    assert "string_too_short" in str(exc_info.value).lower()


def test_initial_create_request_target_segment_max_length_200():
    """GREEN: target_segment must be at most 200 characters."""
    long_seg = "t" * 201
    with pytest.raises(ValidationError) as exc_info:
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment=long_seg,
            objective="Analyze trends here and now",
        )
    assert "string_too_long" in str(exc_info.value).lower()
