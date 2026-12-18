"""Phase 5 Request Body Mapping Tests."""
import asyncio
from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import uuid4


def run_async(coro):
    try:
        return asyncio.get_event_loop().run_until_complete(coro)
    except RuntimeError:
        return asyncio.run(coro)


class TestRequestBodyMappingExplicitAllowlist:
    """RED test: Verify explicit allowlist filtering fails closed on unknown fields."""

    def test_unknown_field_rejected_fail_closed(self):
        """RED: Unknown non-envelope fields must cause INVALID_REQUEST_BODY error."""
        from app.main import _bounded_worker_task, _map_request_body_to_research_state

        valid_post_request_body_with_unknown = {
            "market": "valid market field",
            "target_segment": "valid target segment field",
            "objective": "valid objective field",
            "geography": "Latin America",
            "language": "es-419",
            "max_results_per_query": 7,
            "contract_version": "1.0",
            "execution_id": str(uuid4()),
            "deadline_at": (datetime.now(timezone.utc) + __import__("datetime").timedelta(hours=1)).isoformat(),
            "unknown_business_field": "this field was never documented",
        }

        print("\n=== RED EVIDENCE: Unknown field handling ===")

        try:
            result = _map_request_body_to_research_state(valid_post_request_body_with_unknown)
            print("FAIL (RED): Mapping succeeded despite unknown field")
            assert False, "Mapping should have failed on unknown field"
        except ValueError as e:
            print(f"PASS (RED): Mapping rejected with ValueError: {e}")

        mock_checkpointer = MagicMock()
        mock_checkpointer.get_tuple.return_value = None
        captured_finalizes = []

        def track_finalize(execution_id, state, result_body=None, error_code=None, fencing_token=None):
            captured_finalizes.append({"execution_id": execution_id, "state": state, "error_code": error_code})

        mock_store = MagicMock()
        mock_store.finalize_execution = track_finalize
        mock_graph = MagicMock()

        async def capture_astream(state, config):
            raise RuntimeError("Graph should not receive invalid state")

        mock_graph.astream = capture_astream
        execution_id = str(uuid4())
        fencing_token = str(uuid4())

        def mock_get_execution(execution_id):
            return {
                'execution_id': execution_id, 'job_id': str(uuid4()), 'attempt_id': str(uuid4()),
                'idempotency_key_digest': 'digest123', 'request_body': valid_post_request_body_with_unknown,
                'request_digest': 'req_digest_123', 'state': 'accepted',
                'deadline_at': valid_post_request_body_with_unknown['deadline_at'],
            }

        mock_store.get_execution = mock_get_execution

        async def run_test():
            return await _bounded_worker_task(mock_store, mock_checkpointer, mock_graph, execution_id, fencing_token, "accepted")

        result = run_async(run_test())

        assert len(captured_finalizes) > 0, "Finalize must be called"
        error_code = captured_finalizes[0].get("error_code")

        print(f"\n=== RED EVIDENCE: Fail-closed ===")
        print(f"Error code: {error_code}")

        assert error_code == "INVALID_REQUEST_BODY", f"Must use INVALID_REQUEST_BODY; got '{error_code}'"


class TestRequestBodyMappingExplicitAllowlistShape:
    """GREEN test: After fix, verify exact allowlist shape enforced."""

    def test_allowlist_excludes_contract_envelope_and_unknown(self):
        """GREEN: Verify only allowlisted fields pass to graph state."""
        from app.main import _map_request_body_to_research_state

        valid_request_body = {
            "contract_version": "1.0", "job_id": str(uuid4()), "attempt_id": str(uuid4()),
            "execution_id": str(uuid4()),
            "deadline_at": (datetime.now(timezone.utc) + __import__("datetime").timedelta(hours=1)).isoformat(),
            "market": "sustainable energy", "target_segment": "mid-market enterprises",
            "objective": "competitive landscape analysis", "geography": None, "language": "es", "max_results_per_query": 3,
        }

        result = _map_request_body_to_research_state(valid_request_body)
        print(f"\n=== GREEN EVIDENCE: Mapped state keys: {sorted(result.keys())}")

        excluded_fields = {"contract_version", "job_id", "attempt_id", "execution_id", "deadline_at"}
        found_excluded = set(result.keys()) & excluded_fields
        assert len(found_excluded) == 0, f"Excluded fields must not appear; found: {found_excluded}"

        allowed_fields = {"market", "target_segment", "objective", "geography", "language", "max_results_per_query"}
        missing_allowed = allowed_fields - set(result.keys())
        assert len(missing_allowed) == 0, f"All allowlisted fields must appear; missing: {missing_allowed}"

        print("SUCCESS: All assertions passed")
        print("=== GREEN EVIDENCE PASSED ===")


if __name__ == "__main__":
    import sys
    
    test1 = TestRequestBodyMappingExplicitAllowlist()
    try:
        test1.test_unknown_field_rejected_fail_closed()
        print("PASS\n=== GREEN ===")
    except AssertionError as e:
        print(f"FAIL (RED): {e}\n=== RED ===")

    sys.exit(1)
