"""Tests for ExecutorJob schema validation (F2 T2).

Mirrors the ResearchJob schema pattern: validators enforce the same constraints
as the database CHECK constraints (migration 006), plus a CONSISTENT transition
map. The research drift (schemas allowing failed->prepared while the repository
does not) must not repeat here: the map is defined once and shared.
"""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.executor_job import (
    EXECUTOR_JOB_STATUSES,
    EXECUTOR_JOB_ATTEMPT_STATUSES,
    EXECUTOR_ARTIFACT_REPORT_STATUSES,
    EXECUTOR_DECISION_TYPES,
    EXECUTOR_VALID_TRANSITIONS,
    ExecutorJobInitialCreateRequest,
    ExecutorJobCreateRequest,
    ExecutorJobAttemptCreateRequest,
    ExecutorArtifactVersionCreateRequest,
    ExecutorDecisionCreateRequest,
    _validate_valid_transition,
)


# --- Enums match migration 006 CHECK constraints ---


def test_job_statuses_match_migration_enum():
    assert EXECUTOR_JOB_STATUSES == (
        "submitted",
        "executing",
        "review_required",
        "approved",
        "rejected",
        "failed",
        "reconciliation_required",
        "cancelled",
    )


def test_job_statuses_exclude_research_only_states():
    # The executor does not research, and does not converse (no clarification).
    assert "researching" not in EXECUTOR_JOB_STATUSES
    assert "needs_clarification" not in EXECUTOR_JOB_STATUSES


def test_attempt_statuses_match_migration_enum():
    assert EXECUTOR_JOB_ATTEMPT_STATUSES == (
        "prepared",
        "running",
        "outcome_unknown",
        "succeeded",
        "failed",
    )


def test_artifact_report_statuses_exclude_insufficient_evidence():
    # Executor products complete or complete-with-warnings; no evidence gate.
    assert EXECUTOR_ARTIFACT_REPORT_STATUSES == ("completed", "completed_with_warnings")


def test_decision_types_binary():
    assert EXECUTOR_DECISION_TYPES == ("approved", "rejected")


# --- Initial create request (conversation-bound, brief in request) ---


def test_initial_create_request_accepts_conversation_and_brief():
    req = ExecutorJobInitialCreateRequest(
        conversation_id=uuid4(),
        executor_brief={
            "concept": {"title_stem": "recetario", "niche": "gastronomia"},
            "mvp_scope": {"format": "pdf", "first_version": "25 recetas"},
        },
    )
    assert req.conversation_id is not None
    assert req.executor_brief["concept"]["title_stem"] == "recetario"


def test_initial_create_request_rejects_empty_brief():
    with pytest.raises(ValidationError):
        ExecutorJobInitialCreateRequest(conversation_id=uuid4(), executor_brief={})


def test_initial_create_request_rejects_non_dict_brief():
    with pytest.raises(ValidationError):
        ExecutorJobInitialCreateRequest(conversation_id=uuid4(), executor_brief="not-a-dict")


def test_initial_create_request_rejects_missing_conversation_id():
    with pytest.raises(ValidationError):
        ExecutorJobInitialCreateRequest(executor_brief={"concept": {}, "mvp_scope": {}})


# --- Generic create request mirrors CHECK on request_json ---


def test_create_request_rejects_empty_request_json():
    with pytest.raises(ValidationError):
        ExecutorJobCreateRequest(conversation_id=uuid4(), request_json={})


def test_create_request_current_version_defaults_none():
    req = ExecutorJobCreateRequest(conversation_id=uuid4(), request_json={"concept": {}})
    assert req.current_version is None


def test_create_request_rejects_non_positive_current_version():
    with pytest.raises(ValidationError):
        ExecutorJobCreateRequest(
            conversation_id=uuid4(), request_json={"concept": {}}, current_version=0
        )


# --- Transition map is consistent and strict ---


def test_transition_map_covers_every_job_status():
    for status in EXECUTOR_JOB_STATUSES:
        assert status in EXECUTOR_VALID_TRANSITIONS["job"]


def test_transition_map_covers_every_attempt_status():
    for status in EXECUTOR_JOB_ATTEMPT_STATUSES:
        assert status in EXECUTOR_VALID_TRANSITIONS["attempt"]


def test_transition_job_valid_paths():
    _validate_valid_transition("submitted", "executing", "job")
    _validate_valid_transition("executing", "review_required", "job")
    _validate_valid_transition("review_required", "approved", "job")
    _validate_valid_transition("review_required", "rejected", "job")


def test_transition_job_rejects_direct_review_from_submitted():
    with pytest.raises(ValueError):
        _validate_valid_transition("submitted", "review_required", "job")


def test_transition_job_terminal_states_have_no_successors():
    for terminal in ("approved", "rejected", "failed", "cancelled"):
        assert EXECUTOR_VALID_TRANSITIONS["job"][terminal] == []
        with pytest.raises(ValueError):
            _validate_valid_transition(terminal, "executing", "job")


def test_transition_reconciliation_cannot_jump_to_decision():
    with pytest.raises(ValueError):
        _validate_valid_transition("reconciliation_required", "approved", "job")


def test_transition_attempt_valid_paths():
    _validate_valid_transition("prepared", "running", "attempt")
    _validate_valid_transition("running", "succeeded", "attempt")


def test_transition_attempt_terminal_succeeded():
    assert EXECUTOR_VALID_TRANSITIONS["attempt"]["succeeded"] == []
    with pytest.raises(ValueError):
        _validate_valid_transition("succeeded", "running", "attempt")


def test_transition_unknown_state_accepted_for_initial_creation():
    # None means initial creation: any status is acceptable.
    _validate_valid_transition(None, "submitted", "job")
    _validate_valid_transition(None, "prepared", "attempt")


# --- CHECK-mirroring validators ---


def test_attempt_create_accepts_valid_digest():
    req = ExecutorJobAttemptCreateRequest(
        job_id=uuid4(),
        attempt_no=1,
        agent_execution_id="exec-abc",
        request_digest="a" * 64,
    )
    assert req.request_digest == "a" * 64


def test_attempt_create_rejects_non_hex_digest():
    with pytest.raises(ValidationError):
        ExecutorJobAttemptCreateRequest(
            job_id=uuid4(),
            attempt_no=1,
            agent_execution_id="exec-abc",
            request_digest="z" * 64,
        )


def test_attempt_create_rejects_wrong_digest_length():
    with pytest.raises(ValidationError):
        ExecutorJobAttemptCreateRequest(
            job_id=uuid4(),
            attempt_no=1,
            agent_execution_id="exec-abc",
            request_digest="abc",
        )


def test_artifact_create_rejects_empty_product_jsonb():
    with pytest.raises(ValidationError):
        ExecutorArtifactVersionCreateRequest(
            job_id=uuid4(),
            attempt_id=uuid4(),
            version=1,
            schema_version="1.0",
            report_status="completed",
            product_jsonb={},
            content_digest="a" * 64,
        )


def test_artifact_create_rejects_invalid_report_status():
    with pytest.raises(ValidationError):
        ExecutorArtifactVersionCreateRequest(
            job_id=uuid4(),
            attempt_id=uuid4(),
            version=1,
            schema_version="1.0",
            report_status="insufficient_evidence",
            product_jsonb={"spec": {}},
            content_digest="a" * 64,
        )


def test_decision_create_requires_uuid_idempotency_key():
    req = ExecutorDecisionCreateRequest(
        job_id=uuid4(),
        artifact_version_id=uuid4(),
        decision="approved",
        actor_user_id=uuid4(),
        content_digest="a" * 64,
        idempotency_key=uuid4(),
    )
    assert req.decision == "approved"


def test_decision_create_rejects_invalid_decision():
    with pytest.raises(ValidationError):
        ExecutorDecisionCreateRequest(
            job_id=uuid4(),
            artifact_version_id=uuid4(),
            decision="maybe",
            actor_user_id=uuid4(),
            content_digest="a" * 64,
            idempotency_key=uuid4(),
        )