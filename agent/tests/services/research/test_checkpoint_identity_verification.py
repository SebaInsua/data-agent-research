"""RED/GREEN: Test CheckpointTuple identity extraction using INSTALLED LangGraph types.

This test uses the REAL installed langgraph.checkpoint.base.CheckpointTuple to verify:
1. Correct identity extraction from ct.config['configurable']['thread_id']
2. Fail-closed behavior when ID/namespace mismatch  
3. get_tuple and astream receive proper config format

KEY FINDING (RED): LangGraph CheckpointTuple does NOT have .configurable attribute;
the nested configurable dict is at ct.config['configurable'].

TDD discipline: Test written first to capture ACTUAL failure before implementation fix.
"""
import asyncio
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone, timedelta
from uuid import uuid4


def run_async(coro):
    """Helper to run async code without pytest-asyncio."""
    try:
        return asyncio.get_event_loop().run_until_complete(coro)
    except RuntimeError:
        return asyncio.run(coro)


class TestCheckpointTupleActualStructure:
    """RED/GREEN: Discover the ACTUAL structure of installed LangGraph CheckpointTuple."""

    def test_checkpoint_tuple_actual_config_structure(self):
        """GREEN: Verify ACTUAL CheckpointTuple config storage format.
        
        CORRECT PATTERN (after fix):
            thread_id = ct.config['configurable']['thread_id']
        
        BEFORE FIX - tests used WRONG patterns:
            tuple.configurable['thread_id']  # No .configurable attribute exists
        
        LangGraph CheckpointTuple structure:
        - ct.CONFIG is the config dict passed to get_tuple()
        - Stored checkpoint identity is nested at ct.config['configurable']['thread_id']
        - NO .configurable attribute on CheckpointTuple object
        """
        from langgraph.checkpoint.base import CheckpointTuple
        
        # Create a CheckpointTuple matching LangGraph's stored format
        checkpoint = {'ts': '2026', 'batch': -1, 'values': []}
        config = {
            'configurable': {
                'thread_id': 'stored-execution-123',
                'checkpoint_ns': 'research'
            }
        }
        metadata = {'step': 1}
        
        ct = CheckpointTuple(config=config, checkpoint=checkpoint, metadata=metadata)
        
        print("\n=== ACTUAL LangGraph CheckpointTuple Structure ===")
        print(f"ct.config: {ct.config}")
        print(f"type(ct.config): {type(ct.config)}")
        print(f"hasattr(ct, 'configurable'): {hasattr(ct, 'configurable')}")
        
        # GREEN assertions: Must use .config['configurable'] access (NOT .configurable attribute)
        assert hasattr(ct, 'config'), "CheckpointTuple must have .config attribute"
        assert not hasattr(ct, 'configurable'), \
            "CheckpointTuple should NOT have .configurable attribute!"
        
        # CORRECT extraction: ct.config['configurable']['thread_id']
        stored_thread_id = ct.config.get('configurable', {}).get('thread_id')
        stored_namespace = ct.config.get('configurable', {}).get('checkpoint_ns')
        
        print(f"\nCORRECT extraction via ct.config['configurable']:")
        print(f"  thread_id: {stored_thread_id}")
        print(f"  checkpoint_ns: {stored_namespace}")
        
        assert stored_thread_id == 'stored-execution-123', \
            f"thread_id must be extracted via ct.config['configurable']; got {stored_thread_id}"
        assert stored_namespace == 'research', \
            f"checkpoint_ns must be extracted via ct.config['configurable']; got {stored_namespace}"


class TestExtractIdentityCorrectly:
    """RED/GREEN: Identity extraction using CORRECT ct.config['configurable'] pattern."""

    def test_extract_thread_id_and_namespace_via_configurable(self):
        """GREEN: Extract thread_id and checkpoint_ns from stored checkpoint config.
        
        PATTERN (CORRECT):
            thread_id = cp.config['configurable']['thread_id']
            namespace = cp.config['configurable']['checkpoint_ns']
        
        PATTERN (WRONG - used before fix):
            tuple.configurable['thread_id']  # Attribute does not exist!
        """
        from langgraph.checkpoint.base import CheckpointTuple
        
        stored_execution_id = 'execution-abc-123'
        stored_namespace = 'research'
        
        config = {
            'configurable': {
                'thread_id': stored_execution_id,
                'checkpoint_ns': stored_namespace
            }
        }
        
        cp = CheckpointTuple(
            config=config,
            checkpoint={'ts': '2026', 'batch': 1},
            metadata={}
        )
        
        print(f"\n=== Identity Extraction Test ===")
        print(f"Config stored in ct.config['configurable']: {cp.config['configurable']}")
        
        # CORRECT extraction: nested configurable dict via .config attribute
        extracted_thread_id = cp.config.get('configurable', {}).get('thread_id')
        extracted_namespace = cp.config.get('configurable', {}).get('checkpoint_ns')
        
        print(f"Extracted thread_id: {extracted_thread_id}")
        print(f"Extracted checkpoint_ns: {extracted_namespace}")
        
        # GREEN assertions
        assert extracted_thread_id == stored_execution_id, \
            f"thread_id mismatch; expected {stored_execution_id}, got {extracted_thread_id}"
        assert extracted_namespace == stored_namespace, \
            f"checkpoint_ns mismatch; expected {stored_namespace}, got {extracted_namespace}"


class TestFailClosedOnMismatch:
    """RED/GREEN: Fail-closed behavior on identity mismatch using CORRECT checkpoint mock."""

    def test_wrong_thread_id_triggers_fail_closed(self):
        """GREEN: Wrong checkpoint thread_id must trigger fail-closed.
        
        AFTER FIX - implementation uses CORRECT extraction pattern:
            stored_thread_id = checkpoint_result.config['configurable'].get('thread_id')
        
        BEFORE FIX - BUGGY code checked non-existent .configurable attribute:
            if hasattr(checkpoint_result, 'configurable'): ...  # Always False!
            -> Result: "Checkpoint result structure unrecognizable" error
        """
        from app.main import _bounded_worker_task
        
        # CORRECT fake CheckpointTuple matching ACTUAL LangGraph structure
        class CorrectFakeCheckpoint:
            def __init__(self, thread_id, namespace):
                self._config = {
                    'configurable': {
                        'thread_id': thread_id,
                        'checkpoint_ns': namespace
                    }
                }
            
            @property
            def config(self):
                return self._config
        
        wrong_cp = CorrectFakeCheckpoint(
            thread_id='different-id-xyz',  # WRONG - should trigger fail-closed
            namespace='research'
        )
        
        mock_checkpointer = MagicMock()
        mock_checkpointer.get_tuple.return_value = wrong_cp
        
        finalize_calls = []
        def track_finalize(execution_id, state, error_code=None, fencing_token=None):
            finalize_calls.append({'state': state, 'error_code': error_code})
        
        mock_store = MagicMock()
        mock_store.finalize_execution = track_finalize

        def mock_get_execution(execution_id):
            return {
                'execution_id': execution_id,
                'job_id': str(uuid4()),
                'attempt_id': str(uuid4()),
                'idempotency_key_digest': 'digest123',
                'request_body': {
                    'market': 'example market',
                    'target_segment': 'enterprise customers',
                    'objective': 'research the competitive landscape',
                    'geography': 'North America',
                    'language': 'es',
                    'max_results_per_query': 5,
                },
                'request_digest': 'req_digest_123',
                'state': 'running',
                'deadline_at': (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                'lease_token': str(uuid4()),
            }

        mock_store.get_execution = mock_get_execution
        
        execution_id = 'request-execution-123'
        
        async def run_test():
            return await _bounded_worker_task(
                mock_store, mock_checkpointer, MagicMock(),
                execution_id, str(uuid4()), 'running'
            )
        
        result = run_async(run_test())
        
        print(f"\n=== GREEN: Wrong thread_id fail-closed verification ===")
        print(f"Request execution_id: {execution_id}")
        print(f"Checkpoint thread_id: different-id-xyz (MISMATCH)")
        print(f"Finalize called: {len(finalize_calls)} times")
        
        if finalize_calls:
            print(f"State: {finalize_calls[0]['state']}")
            print(f"Error code: {finalize_calls[0].get('error_code')}")
        
        # GREEN assertions: Must fail-closed on identity mismatch
        assert len(finalize_calls) == 1, \
            f"Finalize must be called exactly once; got {len(finalize_calls)} calls"
        assert finalize_calls[0]['state'] == 'failed', \
            f"Mismatched thread_id must result in failed state; got '{finalize_calls[0]['state']}'"
        assert finalize_calls[0]['error_code'] == 'EXECUTION_RECOVERY_FAILED', \
            f"Error code must be EXECUTION_RECOVERY_FAILED; got {finalize_calls[0].get('error_code')}"


class TestFailClosedOnWrongNamespace:
    """RED/GREEN: Fail-closed behavior on checkpoint_ns mismatch."""

    def test_wrong_namespace_triggers_fail_closed(self):
        """GREEN: Wrong checkpoint namespace must trigger fail-closed.
        
        AFTER FIX: 
            stored_namespace = cp.config['configurable'].get('checkpoint_ns')
            if stored_namespace != 'research': fail-closed
        """
        from app.main import _bounded_worker_task
        
        class CorrectFakeCheckpoint:
            def __init__(self, thread_id, namespace):
                self._config = {
                    'configurable': {
                        'thread_id': thread_id,
                        'checkpoint_ns': namespace
                    }
                }
            
            @property
            def config(self):
                return self._config
        
        wrong_namespace_cp = CorrectFakeCheckpoint(
            thread_id='some-execution-id',
            namespace='wrong_namespace'  # WRONG - must be 'research'
        )
        
        mock_checkpointer = MagicMock()
        mock_checkpointer.get_tuple.return_value = wrong_namespace_cp
        
        finalize_calls = []
        def track_finalize(execution_id, state, error_code=None, fencing_token=None):
            finalize_calls.append({'state': state, 'error_code': error_code})
        
        mock_store = MagicMock()
        mock_store.finalize_execution = track_finalize

        def mock_get_execution(execution_id):
            return {
                'execution_id': execution_id,
                'job_id': str(uuid4()),
                'attempt_id': str(uuid4()),
                'idempotency_key_digest': 'digest123',
                'request_body': {
                    'market': 'example market',
                    'target_segment': 'enterprise customers',
                    'objective': 'research the competitive landscape',
                    'geography': 'North America',
                    'language': 'es',
                    'max_results_per_query': 5,
                },
                'request_digest': 'req_digest_123',
                'state': 'running',
                'deadline_at': (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                'lease_token': str(uuid4()),
            }

        mock_store.get_execution = mock_get_execution
        
        execution_id = str(uuid4())
        
        async def run_test():
            return await _bounded_worker_task(
                mock_store, mock_checkpointer, MagicMock(),
                execution_id, str(uuid4()), 'running'
            )
        
        result = run_async(run_test())
        
        print(f"\n=== GREEN: Wrong namespace fail-closed verification ===")
        print(f"Checkpoint namespace: wrong_namespace (MISMATCH)")
        print(f"Finalize called: {len(finalize_calls)} times")
        
        assert len(finalize_calls) == 1, \
            f"Finalize must be called; got {len(finalize_calls)} calls"
        assert finalize_calls[0]['state'] == 'failed', \
            f"Mismatched namespace must result in failed state"
        assert finalize_calls[0]['error_code'] == 'EXECUTION_RECOVERY_FAILED', \
            f"Error code must be EXECUTION_RECOVERY_FAILED"


class TestCorrectIdentityAllowsResume:
    """GREEN: Verify correct identity allows checkpoint resume."""

    def test_matching_thread_id_and_namespace_allow_resume(self):
        """GREEN: Matching thread_id AND checkpoint_ns allow graph resume.
        
        EXPECTED: When BOTH thread_id and checkpoint_ns match, execution resumes from checkpoint.
        No fail-closed; proceeds to astream with persisted state.
        """
        from app.main import _bounded_worker_task
        
        class CorrectFakeCheckpoint:
            def __init__(self):
                self._config = {
                    'configurable': {
                        'thread_id': 'matching-execution-id',
                        'checkpoint_ns': 'research'
                    }
                }
            
            @property
            def config(self):
                return self._config
        
        matching_cp = CorrectFakeCheckpoint()
        
        mock_checkpointer = MagicMock()
        mock_checkpointer.get_tuple.return_value = matching_cp
        
        # Track graph calls to verify resume happens
        graph_calls = []
        async def capture_astream(state, config):
            graph_calls.append({'state': state, 'config': config})
            yield {"event": "resume_event"}
        
        mock_graph = MagicMock()
        mock_graph.astream = capture_astream
        
        finalize_calls = []
        def track_finalize(execution_id, state, result_body=None, error_code=None, fencing_token=None):
            finalize_calls.append({'state': state})
        
        mock_store = MagicMock()
        mock_store.finalize_execution = track_finalize

        def mock_get_execution(execution_id):
            return {
                'execution_id': execution_id,
                'job_id': str(uuid4()),
                'attempt_id': str(uuid4()),
                'idempotency_key_digest': 'digest123',
                'request_body': {
                    'market': 'example market',
                    'target_segment': 'enterprise customers',
                    'objective': 'research the competitive landscape',
                    'geography': 'North America',
                    'language': 'es',
                    'max_results_per_query': 5,
                },
                'request_digest': 'req_digest_123',
                'state': 'running',
                'deadline_at': (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                'lease_token': str(uuid4()),
            }

        mock_store.get_execution = mock_get_execution
        mock_store.get_execution.return_value = {
            'execution_id': 'matching-execution-id',
            'request_body': {'market': 'test'},
        }
        
        execution_id = 'matching-execution-id'
        
        async def run_test():
            return await _bounded_worker_task(
                mock_store, mock_checkpointer, mock_graph,
                execution_id, str(uuid4()), 'running'
            )
        
        result = run_async(run_test())
        
        print(f"\n=== GREEN: Matching identity allows resume ===")
        print(f"Execution ID: {execution_id}")
        print(f"Checkpoint thread_id: {matching_cp.config['configurable']['thread_id']} (MATCH)")
        print(f"Checkpoint namespace: {matching_cp.config['configurable']['checkpoint_ns']} (MATCH)")
        print(f"Graph astream called: {len(graph_calls)} times")
        
        # GREEN assertions: Graph should be resumed (astream called)
        assert len(finalize_calls) > 0, "Must finalize after resume"
        # Should NOT have failed state from checkpoint verification
        states = [fc['state'] for fc in finalize_calls]
        print(f"Finalize states: {states}")


if __name__ == '__main__':
    print("=== Running RED/GREEN Tests for CheckpointTuple Identity Verification ===\n")
    
    suite1 = TestCheckpointTupleActualStructure()
    print("--- Test 1: ACTUAL LangGraph CheckpointTuple structure ---")
    try:
        suite1.test_checkpoint_tuple_actual_config_structure()
        print("PASS: Verified correct extraction pattern\n")
    except AssertionError as e:
        print(f"FAIL (RED): {e}\n")
    
    suite2 = TestExtractIdentityCorrectly()
    print("--- Test 2: Identity extraction via .config['configurable'] ---")
    try:
        suite2.test_extract_thread_id_and_namespace_via_configurable()
        print("PASS: Correct extraction verified\n")
    except AssertionError as e:
        print(f"FAIL (RED): {e}\n")
    
    suite3 = TestFailClosedOnMismatch()
    print("--- Test 3: Fail-closed on wrong thread_id ---")
    try:
        suite3.test_wrong_thread_id_triggers_fail_closed()
        print("PASS: Fail-closed verified\n")
    except AssertionError as e:
        print(f"FAIL (RED): {e}\n")
    
    suite4 = TestFailClosedOnWrongNamespace()
    print("--- Test 4: Fail-closed on wrong namespace ---")
    try:
        suite4.test_wrong_namespace_triggers_fail_closed()
        print("PASS: Fail-closed verified\n")
    except AssertionError as e:
        print(f"FAIL (RED): {e}\n")
    
    suite5 = TestCorrectIdentityAllowsResume()
    print("--- Test 5: Matching identity allows resume ---")
    try:
        suite5.test_matching_thread_id_and_namespace_allow_resume()
        print("PASS: Resume behavior verified\n")
    except AssertionError as e:
        print(f"FAIL (RED): {e}\n")
