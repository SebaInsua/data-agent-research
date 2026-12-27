"""Tests for ResearchJob schema validation - focused on initial request structure.

Added T2 S2: Tests for previous_job_id optional field support (research continuation).
"""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.research_job import (
    ResearchJobInitialCreateRequest,
    _validate_valid_transition,
)


def test_status_response_progress_optional_passthrough():
    """F6 T3: ResearchJobStatusResponse exposes an optional progress passthrough."""
    from datetime import datetime, timezone

    from app.schemas.research_job import ResearchJobStatusResponse

    now = datetime.now(timezone.utc)
    base = {
        "job_id": uuid4(),
        "conversation_id": uuid4(),
        "request_json": {"market": "fintech"},
        "status": "researching",
        "created_at": now,
        "updated_at": now,
    }
    default = ResearchJobStatusResponse(**base)
    assert default.progress is None

    forwarded = ResearchJobStatusResponse(
        **base,
        progress={"current_node": "research_planner", "node_updated_at": "2026-12-18T00:01:00Z"},
    )
    assert forwarded.progress == {"current_node": "research_planner", "node_updated_at": "2026-12-18T00:01:00Z"}


def test_researching_to_cancelled_transition_allowed():
    """F5 T1: a user-initiated cancel must allow researching -> cancelled."""
    _validate_valid_transition("researching", "cancelled", "job")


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


class TestResearchJobInitialCreateRequestContinuation:
    """Tests for ResearchJobInitialCreateRequest continuation support (T2 S2).

    ResearchJobInitialCreateRequest is the schema POST /research-jobs actually
    consumes (market/target_segment/objective), so continuation tests target it.
    """

    def test_initial_create_request_accepts_previous_job_id_none(self):
        """previous_job_id can be explicitly set to None (default behavior)."""
        request = ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment="retail_investors",
            objective="Analyze trends here and now",
            previous_job_id=None,
        )
        assert request.previous_job_id is None

    def test_initial_create_request_accepts_previous_job_id_uuid(self):
        """previous_job_id can be set to a valid UUID for continuation."""
        prev_job_id = uuid4()
        request = ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment="retail_investors",
            objective="Analyze trends here and now",
            previous_job_id=prev_job_id,
        )
        assert request.previous_job_id == prev_job_id

    def test_initial_create_request_previous_job_id_optional_default_none(self):
        """previous_job_id is optional and defaults to None (backward compatible)."""
        request = ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment="retail_investors",
            objective="Analyze trends here and now",
        )
        assert request.previous_job_id is None


def test_initial_create_request_research_type_default_market_validation():
    """S4: research_type is optional and defaults to market_validation (backward compatible)."""
    request = ResearchJobInitialCreateRequest(
        conversation_id=uuid4(),
        market="finance",
        target_segment="retail_investors",
        objective="Analyze trends here and now",
    )
    assert request.research_type == "market_validation"


def test_initial_create_request_accepts_niche_discovery():
    """S1/S2: research_type niche_discovery is accepted for autonomous niche discovery."""
    request = ResearchJobInitialCreateRequest(
        conversation_id=uuid4(),
        market="digital products",
        target_segment="creators",
        objective="Find the most profitable niches",
        research_type="niche_discovery",
    )
    assert request.research_type == "niche_discovery"


def test_initial_create_request_rejects_invalid_research_type():
    """research_type only accepts the two known values."""
    with pytest.raises(ValidationError):
        ResearchJobInitialCreateRequest(
            conversation_id=uuid4(),
            market="finance",
            target_segment="retail_investors",
            objective="Analyze trends here and now",
            research_type="crypto",
        )


# ===== T2 (research-human-in-the-loop): complement request schema =====


def test_complement_request_accepts_valid_payload():
    """S1: material + CAS current_status accepted for a needs_clarification job."""
    from app.schemas.research_job import ResearchJobComplementRequest

    request = ResearchJobComplementRequest(
        material="Notas pegadas por el usuario.",
        current_status="needs_clarification",
    )
    assert request.material == "Notas pegadas por el usuario."
    assert request.current_status == "needs_clarification"


def test_complement_request_rejects_empty_material():
    from app.schemas.research_job import ResearchJobComplementRequest

    with pytest.raises(ValidationError):
        ResearchJobComplementRequest(material="", current_status="needs_clarification")


def test_complement_request_rejects_whitespace_only_material():
    from app.schemas.research_job import ResearchJobComplementRequest

    with pytest.raises(ValidationError):
        ResearchJobComplementRequest(material="   ", current_status="needs_clarification")


def test_complement_request_rejects_unknown_current_status():
    from app.schemas.research_job import ResearchJobComplementRequest

    with pytest.raises(ValidationError):
        ResearchJobComplementRequest(material="texto", current_status="estado_inventado")
