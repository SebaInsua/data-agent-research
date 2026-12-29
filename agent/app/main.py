from contextlib import asynccontextmanager
import asyncio
import logging
import json
import hashlib
import sys
import threading
from datetime import datetime, timezone, timedelta
from typing import Any
from fastapi import FastAPI, HTTPException

from app.api.routes.tasks import router as tasks_router
from app.api.routes.research import router as research_router, execution_router as research_execution_router
from app.core.config import get_settings
from app.graph.graph import build_graph
from app.graph.research.graph import build_research_graph
from app.services.database_service import (
    create_async_research_resources,
    create_database_resources,
)
from app.services.research_execution_store import (
    ResearchExecutionStore, 
    LEASE_DURATION_SECONDS, 
    HEARTBEAT_INTERVAL_SECONDS,
    MAX_RESULT_SIZE_MIB,
    ERROR_CODES,
    compute_idempotency_key_digest,
    sha256_hex,
)
from app.api.routes.executor import executor_execution_router
from app.graph.executor.graph import build_executor_graph
from app.nodes.executor.assemble_product import assemble_product
from app.services.executor_execution_store import ExecutorExecutionStore

# Populate os.environ from agent/.env at import time: the research routes read
# DATA_AGENT_SERVICE_BEARER_TOKEN via os.getenv, and pydantic Settings does not
# export .env values to os.environ. Explicit path keeps this cwd-independent;
# existing process env vars win (override=False is the default).
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def configure_app_logging() -> None:
    """Route application loggers to stdout at INFO (S2 research-followups).

    Under uvicorn the root logger stays at WARNING (uvicorn configures only
    its own loggers), so app loggers — e.g. the research worker's per-path
    survivors line — propagate into a WARNING root and their INFO records are
    emitted but invisible in the job log. basicConfig installs a stdout
    handler at INFO when the root has no handlers yet; an already-configured
    root (another entry point, a test harness) wins. Called at import time
    here and explicitly by run_dev.py so BOTH entry points surface INFO.
    """
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=logging.INFO,
            stream=sys.stdout,
            format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        )


configure_app_logging()

# psycopg's async pool requires a SelectorEventLoop; on Windows uvicorn's
# default ProactorEventLoop breaks it (PoolTimeout during startup). Pin the
# selector policy on win32 before any event loop is created.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def _configure_windows_selector_loop_for_psycopg() -> None:
    """Select the Windows loop implementation required by psycopg async I/O."""
    selector_policy = getattr(asyncio, "WindowsSelectorEventLoopPolicy", None)
    proactor_policy = getattr(asyncio, "WindowsProactorEventLoopPolicy", None)
    if (
        sys.platform == "win32"
        and selector_policy is not None
        and proactor_policy is not None
        and isinstance(asyncio.get_event_loop_policy(), proactor_policy)
    ):
        asyncio.set_event_loop_policy(selector_policy())


# ASGI servers import this module before creating their event loop. Psycopg's
# async connection pool cannot run on Windows' default ProactorEventLoop.
_configure_windows_selector_loop_for_psycopg()


# =============================================================================
# Request Body Mapping: Contract Envelope -> ResearchState
# =============================================================================

def _map_request_body_to_research_state(request_body: dict) -> dict:
    """
    Map POST request_body to ResearchState graph input using EXPLICIT ALLOWLIST.

    Per T5 S5 bounded correction: use allowlist rather than blacklist approach.
    Fail-closed on unknown fields rather than silently dropping or pass-through.
    
    ALLOWLIST (research domain fields from contract schema):
        - market (required): str, min_length=2, max_length=200
        - target_segment (required): str, min_length=2, max_length=200
        - objective (required): str, min_length=5, max_length=1000
        - geography (optional): str | None, max_length=120
        - language (required, default "es"): str
        - max_results_per_query (optional, default 5): int, ge=1, le=10
        - prior_research (optional): dict | None — continuation context from a previous job
          ({previous_job_id, executive_summary, findings, scores, limitations, evidence_count})
        - prior_decisions (optional): list[dict] — prior review decisions for the
          conversation's jobs, used to re-weight candidates on continuation runs
          ([{"decision": "approved"|"rejected", "market": str | None}])
        - validation_outcomes (optional): list[dict] — real post-publish validation
          outcomes for the conversation's jobs, used to annotate candidates on
          continuation runs ([{"marketplace": str, "title_stem": str,
          "outcome_sales": int | None, "outcome_revenue": float | None,
          "recorded_at": str | None}], newest-first, capped at 20)
        - research_type (optional): str — "market_validation" (default) or
          "niche_discovery"; any other value is rejected fail-closed

    EXCLUDED fields (contract envelope metadata):
        - contract_version: API contract version metadata
        - job_id: Backend ResearchJob UUID
        - attempt_id: Backend ResearchJobAttempt UUID
        - execution_id: Public correlation identity UUID
        - deadline_at: RFC 3339 lifecycle timestamp

    FAIL-CLOSED BEHAVIOR:
        Any field not in allowlist causes ValueError with INVALID_REQUEST_BODY error code.
        This protects against silent data loss and contract drift issues.

    Args:
        request_body: Raw POST request dict with contract envelope + domain fields
    
    Returns:
        Filtered dict containing ONLY ResearchState-compatible keys with exact values.
    
    Raises:
        ValueError: If unknown field present OR any required domain field missing. Error includes specific field name for debugging.
    """
    # ALLOWLIST: research domain fields from contract schema
    ALLOWLIST_FIELDS = {
        'market',           # required
        'target_segment',   # required
        'objective',        # required
        'geography',        # optional
        'language',         # required, default "es"
        'max_results_per_query',  # optional, default 5
        'prior_research',        # optional continuation context (dict | None)
        'prior_decisions',       # optional prior decisions for evaluator re-weighting (list[dict])
        'validation_outcomes',   # optional real post-publish validation outcomes for evaluator annotation (list[dict])
        'use_data_connectors',   # optional: activate real-data connectors (Gumroad, etc.)
        'research_type',         # optional: "market_validation" (default) or "niche_discovery"
    }

    # Valid values for the research_type discriminator (schemas/research.py).
    VALID_RESEARCH_TYPES = ('market_validation', 'niche_discovery')
    
    CONTRACT_ENVELOPE_FIELDS = {
        'contract_version',
        'job_id',
        'attempt_id',
        'execution_id',
        'deadline_at',
    }
    
    REQUIRED_DOMAIN_FIELDS = {'market', 'target_segment', 'objective'}
    
    mapped_state = {}
    unknown_fields = set()
    
    for key, value in request_body.items():
        if key in ALLOWLIST_FIELDS:
            # Known valid field - include
            mapped_state[key] = value
        elif key in CONTRACT_ENVELOPE_FIELDS:
            # Known contract envelope - exclude silently (lifecycle metadata)
            print(f'[DEBUG] Excluded contract-envelope field: {key}')
        else:
            # Unknown field - FAIL CLOSED per T5 S5 bounded correction
            unknown_fields.add(key)
    
    # Fail closed on any unknown fields
    if unknown_fields:
        error_msg = f"Unknown fields in request_body: {unknown_fields}; only allowed fields are: {ALLOWLIST_FIELDS}"
        print(f"[ERROR] {error_msg}")
        raise ValueError(error_msg)
    
    # Fail closed on missing required domain fields
    missing_required = REQUIRED_DOMAIN_FIELDS - set(mapped_state.keys())
    if missing_required:
        error_msg = f"Missing required research domain fields: {missing_required}"
        print(f"[ERROR] {error_msg}")
        raise ValueError(error_msg)

    # Fail closed on an invalid research_type value (known field, unknown value)
    research_type = mapped_state.get('research_type')
    if research_type is not None and research_type not in VALID_RESEARCH_TYPES:
        error_msg = (
            f"Invalid research_type in request_body: {research_type!r}; "
            f"valid values are: {VALID_RESEARCH_TYPES}"
        )
        print(f"[ERROR] {error_msg}")
        raise ValueError(error_msg)

    # Contract-v1 maps the raw request body directly, which bypasses pydantic
    # field defaults. Apply the research schema's default so real-data connectors
    # (Gumroad, Google Trends) run unless the caller explicitly disables them.
    mapped_state.setdefault("use_data_connectors", True)
    # Apply the schema default for the research_type discriminator (S4): absent
    # field keeps today's market_validation behavior byte-for-byte.
    mapped_state.setdefault("research_type", "market_validation")

    print(f"[INFO] Mapped request_body to ResearchState: {len(mapped_state)} domain fields included; keys={list(mapped_state.keys())}")
    
    return mapped_state




# =============================================================================
# Phase 5 Worker Loop and Bounded Task
# =============================================================================

def _setup_logger(app: FastAPI):
    """Set up structured logging for the application."""
    logger = logging.getLogger('agent')
    logger.setLevel(logging.DEBUG)
    handler = logging.StreamHandler()
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    handler.setFormatter(formatter)
    app.logger = logging.getLogger('agent')
    app.logger.addHandler(handler)


async def _run_sync_call_to_completion(function, *args, **kwargs):
    """Drain synchronous I/O before propagating cancellation to its async owner."""
    call_task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(call_task)
    except asyncio.CancelledError:
        try:
            await call_task
        except Exception:
            pass
        raise


async def _get_checkpoint_tuple(checkpointer, config):
    """Use the async checkpoint API when available, preserving sync test doubles."""
    from langgraph.checkpoint.base import BaseCheckpointSaver

    async_get_tuple = getattr(type(checkpointer), "aget_tuple", None)
    if (
        async_get_tuple is not None
        and async_get_tuple is not BaseCheckpointSaver.aget_tuple
    ):
        return await checkpointer.aget_tuple(config)
    return await _run_sync_call_to_completion(checkpointer.get_tuple, config)


async def _bounded_worker_task(store, checkpointer, research_graph, execution_id: str, fencing_token: str, prior_state: str):
    """
    Bounded worker task for processing a claimed execution.

    Per design Sections 7-8:
    - Fresh accepted row (prior_state='accepted'): load request_body from store, map to ResearchState, run graph
    - Expired running row (prior_state='running'): verify checkpoint config identity before resume
    - Concurrent heartbeat during graph execution at EXACTLY 15-second interval
    - Node-boundary cancellation checks -> lead to 'cancelled' finalization on detected
    - Result size check before terminal write
    - Fencing token on all finalize calls
    """
    logger = logging.getLogger('agent')
    
    try:
        # Step 0: Load persisted request_body from execution store (CRITICAL for fresh and recovered)
        exec_row = await _run_sync_call_to_completion(store.get_execution, execution_id=execution_id)
        if not exec_row:
            print(f"[ERROR] Execution row not found for {execution_id}")
            return False, 'failed', None
        
        raw_request_body = exec_row.get('request_body') or {}
        
        # Map request body to ResearchState graph input - filter contract envelope fields
        try:
            mapped_state = _map_request_body_to_research_state(raw_request_body)
            print(f"[INFO] Mapped request_body: {len(mapped_state)} ResearchState fields included")
        except ValueError as e:
            print(f"[ERROR] Failed to map request_body for {execution_id}: {e}")
            await _run_sync_call_to_completion(
                store.finalize_execution,
                execution_id=execution_id,
                state='failed',
                error_code='INVALID_REQUEST_BODY',
                fencing_token=fencing_token
            )
            return False, 'failed', None

        # The graph's report node requires research_id, but the contract-v1 envelope
        # carries no such domain field (the allowlist only maps request fields).
        # Bind the durable execution identity as the research identity for this run.
        mapped_state["research_id"] = str(execution_id)

        # Distinguish fresh accepted from expired-running based on prior_state from claim
        is_fresh_accepted = prior_state == 'accepted'
        
        if is_fresh_accepted:
            print(f"[INFO] Fresh accepted execution {execution_id}: running graph with mapped ResearchState")
        else:
            # Expired-running execution: verify checkpoint config identity before resume
            
            checkpoint_result = await _get_checkpoint_tuple(
                checkpointer,
                {
                    "configurable": {
                        "thread_id": execution_id,
                        "checkpoint_ns": "research"
                    }
                },
            )
            
            if checkpoint_result is None:
                print(f"[ERROR] No checkpoint for {execution_id}; fail-closed")
                await _run_sync_call_to_completion(
                    store.finalize_execution,
                    execution_id=execution_id,
                    state='failed',
                    error_code='EXECUTION_RECOVERY_FAILED',
                    fencing_token=fencing_token
                )
                return False, 'failed', None
            
            stored_thread_id = None
            stored_namespace = None
            
            if hasattr(checkpoint_result, 'config') and isinstance(checkpoint_result.config, dict):
                configurable_dict = checkpoint_result.config.get('configurable', {})
                stored_thread_id = configurable_dict.get('thread_id')
                stored_namespace = configurable_dict.get('checkpoint_ns')
            
            print(f"[INFO] Checkpoint config: thread_id={stored_thread_id}, namespace={stored_namespace}")
            
            if stored_thread_id != execution_id or stored_namespace != "research":
                print(f"[ERROR] Config mismatch for {execution_id}; fail-closed")
                await _run_sync_call_to_completion(
                    store.finalize_execution,
                    execution_id=execution_id,
                    state='failed',
                    error_code='EXECUTION_RECOVERY_FAILED',
                    fencing_token=fencing_token
                )
                return False, 'failed', None
            
            print(f"[INFO] Checkpoint config verified for {execution_id}; resuming from checkpoint")
        
        # Step 3: Start concurrent heartbeat task BEFORE graph execution at EXACTLY 15s interval
        heartbeat_stop_event = asyncio.Event()
        
        async def heartbeat_loop():
            while not heartbeat_stop_event.is_set():
                await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)
                
                if heartbeat_stop_event.is_set():
                    break
                
                success = await _run_sync_call_to_completion(
                    store.heartbeat,
                    execution_id=execution_id,
                    lease_fencing_token=fencing_token
                )
                
                if not success:
                    logger.warning(f"Heartbeat token mismatch for {execution_id}; stopping")
                    heartbeat_stop_event.set()
                    break
        
        heartbeat_task = asyncio.create_task(heartbeat_loop())
        
        try:
            # Resume from the durable checkpoint, not a fresh request input.
            # Passing mapped_state for a running execution restarts the graph input
            # and can replay nodes already represented by the checkpoint.
            graph_input = mapped_state if is_fresh_accepted else None

            # Step 3: Execute graph with mapped state and proper config
            collected_events = []
            cancellation_detected = False
            
            async for event in research_graph.astream(
                graph_input,  # Fresh: filtered state; recovered: resume checkpoint
                config={
                    "configurable": {
                        "thread_id": execution_id,
                        "checkpoint_ns": "research"
                    }
                }
            ):
                if await _check_cancellation_requested(store, execution_id):
                    print(f"[INFO] Cancellation detected for {execution_id}; stopping graph")
                    cancellation_detected = True
                    break
                
                # F6: persist the active graph node as best-effort progress.
                if event:
                    try:
                        await _run_sync_call_to_completion(
                            store.update_progress,
                            execution_id=execution_id,
                            lease_fencing_token=fencing_token,
                            current_node=next(iter(event)),
                        )
                    except Exception:
                        # Progress is best-effort; never interrupt the research.
                        pass
                
                collected_events.append(event)
            
            # Step 4: Stop heartbeat AFTER graph completes
            heartbeat_stop_event.set()
            try:
                await asyncio.wait_for(heartbeat_task, timeout=5.0)
            except asyncio.TimeoutError:
                heartbeat_task.cancel()
                try:
                    await heartbeat_task
                except asyncio.CancelledError:
                    pass
            
            # Step 5: Handle cancellation -> finalize as 'cancelled'
            if cancellation_detected:
                print(f"[INFO] Execution {execution_id} cancelled; finalizing as cancelled")
                await _run_sync_call_to_completion(
                    store.finalize_execution,
                    execution_id=execution_id,
                    state='cancelled',
                    fencing_token=fencing_token
                )
                return True, 'cancelled', None
            
            # Step 6: Finalize with ACTUAL graph result (not synthetic placeholder!)
            print(f"[INFO] Execution {execution_id} completed; persisting actual graph result")
            
            # The graph streams node updates: each event is {node_name: state_delta}.
            # The final report lives in the generate_report node delta, shaped as
            # {"report": {...}, "status": ...}. Flatten it with report_status at the
            # top level so the backend artifact mapping (result.get("report_status"))
            # and the frontend artifact rendering receive the real report instead of
            # an intermediate node snapshot.
            actual_graph_result = None
            for event in reversed(collected_events):
                if isinstance(event, dict) and isinstance(event.get('generate_report'), dict):
                    delta = event['generate_report']
                    report = delta.get('report')
                    if isinstance(report, dict):
                        actual_graph_result = {'report_status': delta.get('status', 'completed'), **report}
                    else:
                        actual_graph_result = delta
                    break

            if actual_graph_result is None and collected_events:
                last_event = collected_events[-1]
                actual_graph_result = last_event if isinstance(last_event, dict) else {}

            if actual_graph_result is None:
                logger.warning(f"No result extracted for {execution_id}; using empty report")
                actual_graph_result = {}
            
            result_body = actual_graph_result
            
            # Size check before finalize (2 MiB hard limit)
            size_bytes = len(json.dumps(result_body).encode('utf-8'))
            if size_bytes > MAX_RESULT_SIZE_MIB * 1024 * 1024:
                print(f"[ERROR] Result size {size_bytes} exceeds {MAX_RESULT_SIZE_MIB} MiB limit")
                await _run_sync_call_to_completion(
                    store.finalize_execution,
                    execution_id=execution_id,
                    state='failed',
                    error_code='RESULT_TOO_LARGE',
                    fencing_token=fencing_token
                )
                return False, 'failed', {'error': 'RESULT_TOO_LARGE'}
            
            await _run_sync_call_to_completion(
                store.finalize_execution,
                execution_id=execution_id,
                state='succeeded',
                result_body=result_body,
                fencing_token=fencing_token
            )
            return True, 'succeeded', result_body
            
        except Exception as e:
            heartbeat_stop_event.set()
            try:
                await asyncio.wait_for(heartbeat_task, timeout=2.0)
            except:
                pass
            
            print(f"[ERROR] Graph execution failed for {execution_id}: {e}")
            await _run_sync_call_to_completion(
                store.finalize_execution,
                execution_id=execution_id,
                state='failed',
                error_code='EXECUTION_FAILED',
                fencing_token=fencing_token
            )
            return False, 'failed', None
        finally:
            heartbeat_stop_event.set()
            if not heartbeat_task.done():
                heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass

    except Exception as e:
        print(f"[ERROR] Worker task failed for {execution_id}: {e}")
        try:
            await _run_sync_call_to_completion(
                store.finalize_execution,
                execution_id=execution_id,
                state='failed',
                error_code='EXECUTION_RECOVERY_FAILED',
                fencing_token=fencing_token
            )
        except Exception as e2:
            print(f"[ERROR] Final finalize failed for {execution_id}: {e2}")
        return False, 'failed', None


async def _check_cancellation_requested(store, execution_id: str) -> bool:
    """Check if cancellation has been requested at node boundary."""
    try:
        exec_data = await _run_sync_call_to_completion(store.get_execution, execution_id=execution_id)
        return exec_data is not None and exec_data.get('state') == 'cancellation_requested'
    except Exception as e:
        logging.getLogger('agent').error(f"Error checking cancellation for {execution_id}: {e}")
        return False


async def _supervisor_loop(app: FastAPI):
    """Supervisor loop for lease-based worker coordination."""
    store = getattr(app.state, 'research_execution_store', None)
    if not store:
        return

    research_graph = getattr(app.state, 'research_graph', None)
    checkpointer = getattr(
        app.state,
        'research_checkpointer',
        getattr(app.state, 'checkpointer', None),
    )

    while True:
        try:
            current_time = datetime.now(timezone.utc)
            
            result = await _run_sync_call_to_completion(
                store.claim_work,
                current_time=current_time,
                lease_duration_seconds=LEASE_DURATION_SECONDS
            )

            if not result:
                await asyncio.sleep(5)
                continue

            execution_id, fencing_token, prior_state = result
            
            app.logger.debug(f"Claimed {execution_id}: prior_state={prior_state}")
            
            success, state, result_data = await _bounded_worker_task(
                store, checkpointer, research_graph, execution_id, fencing_token, prior_state
            )
            
            app.logger.debug(f"Worker done for {execution_id}: success={success}, state={state}")
            
        except Exception as e:
            app.logger.error(f"Supervisor loop error: {e}")
            await asyncio.sleep(5)


def _parse_deadline_at(value):
    """Parse an execution deadline_at (ISO string or datetime) to an aware datetime."""
    if not value:
        return None
    if isinstance(value, datetime):
        deadline = value
    else:
        deadline = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    return deadline


async def _bounded_executor_worker_task(store, executor_graph, execution_id: str, fencing_token: str):
    """Bounded worker task for a claimed executor execution.

    Mirror of _bounded_worker_task adapted to the executor graph. The executor graph
    runs fresh from the persisted brief (no checkpoint resume in F1); a concurrent
    heartbeat runs during execution; the product artifact is the result body.

    S2 (odd/tasks/executor-high-impact.md): the worker honors deadline_at and
    cooperative cancellation. Post-claim checks finalize expired/cancelled work
    without running the graph (the supervisor fork resolves toward post-claim
    finalization so no row is orphaned); during execution, a lifecycle check runs
    at every section boundary inside the content generation loop and the stop
    reason outranks the graph result at finalize time.
    """
    logger = logging.getLogger('agent')

    try:
        exec_row = await _run_sync_call_to_completion(store.get_execution, execution_id=execution_id)
        if not exec_row:
            print(f"[ERROR] Executor execution row not found for {execution_id}")
            return False, 'failed', None

        raw_request_body = exec_row.get('request_body') or {}
        brief = raw_request_body.get('brief')
        if not isinstance(brief, dict):
            print(f"[ERROR] Executor request_body missing brief for {execution_id}")
            await _run_sync_call_to_completion(
                store.finalize_execution,
                execution_id=execution_id,
                state='failed',
                error_code='INVALID_REQUEST_BODY',
                error_detail='Executor request_body is missing a valid brief object',
                fencing_token=fencing_token
            )
            return False, 'failed', None

        graph_input = {"executor_id": str(execution_id), "brief": brief}

        # S2(b): cancellation requested at dispatch time -> finalize cancelled
        # without running the graph. Checked before the deadline: an explicit user
        # request outranks the contract time limit.
        if exec_row.get('state') == 'cancellation_requested':
            print(f"[INFO] Executor {execution_id} cancellation requested before start; finalizing cancelled")
            await _run_sync_call_to_completion(
                store.finalize_execution,
                execution_id=execution_id,
                state='cancelled',
                fencing_token=fencing_token
            )
            return True, 'cancelled', None

        # S2(c): deadline passed at claim -> do not run; finalize failed with the
        # store's existing deadline_exceeded mechanism (error_code DEADLINE_EXCEEDED).
        deadline_at = _parse_deadline_at(exec_row.get('deadline_at'))
        if deadline_at is not None and datetime.now(timezone.utc) > deadline_at:
            print(f"[INFO] Executor {execution_id} deadline passed before start; finalizing failed/deadline_exceeded")
            await _run_sync_call_to_completion(
                store.finalize_execution,
                execution_id=execution_id,
                state='failed',
                error_detail='Deadline exceeded before execution start',
                deadline_exceeded=True,
                fencing_token=fencing_token
            )
            return False, 'failed', None

        # S11 (odd/tasks/executor-quality-wave-2.md): started_at marks when the worker
        # actually starts executing. The claim is not the honest place: a claimed row can
        # be finalized without ever running (cancellation/deadline at dispatch above),
        # and an expired-lease reclaim would otherwise restamp a run that never began.
        # Best-effort: an observability write must never break the execution.
        try:
            store.mark_started(execution_id=execution_id, lease_fencing_token=fencing_token)
        except Exception as e:
            logger.warning(f"Executor {execution_id}: mark_started failed (non-fatal): {e}")

        # S2(b)/(c): section-boundary lifecycle probe for the content generation loop.
        # Reached from content_generator's worker threads (sync store read per boundary,
        # cheap SELECT): state check for cancellation, then deadline_at comparison.
        # The first stop reason is latched; later boundaries return it without a read.
        lifecycle_stop = {"reason": None}
        lifecycle_lock = threading.Lock()

        def lifecycle_check():
            with lifecycle_lock:
                if lifecycle_stop["reason"]:
                    return lifecycle_stop["reason"]
            row = store.get_execution(execution_id)
            reason = None
            if row is not None:
                if row.get('state') == 'cancellation_requested':
                    reason = 'cancelled'
                else:
                    row_deadline = _parse_deadline_at(row.get('deadline_at'))
                    if row_deadline is not None and datetime.now(timezone.utc) > row_deadline:
                        reason = 'deadline_exceeded'
            if reason is not None:
                with lifecycle_lock:
                    if lifecycle_stop["reason"] is None:
                        lifecycle_stop["reason"] = reason
                    return lifecycle_stop["reason"]
            return None

        heartbeat_stop_event = asyncio.Event()

        # S3 (odd/tasks/executor-high-impact.md): best-effort progress reporting.
        # The executor graph runs via ainvoke (no stream events to watch, unlike the
        # research astream loop), so progress is node-callable through the same
        # config.configurable injection channel as T2's lifecycle_check: each graph
        # node reports its own name at start; the nodes swallow any failure (the
        # report_node_progress helper), so a failed write never interrupts the run.
        def progress_reporter(current_node):
            store.update_progress(
                execution_id=execution_id,
                lease_fencing_token=fencing_token,
                current_node=current_node,
            )

        async def heartbeat_loop():
            while not heartbeat_stop_event.is_set():
                await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)
                if heartbeat_stop_event.is_set():
                    break
                success = await _run_sync_call_to_completion(
                    store.heartbeat,
                    execution_id=execution_id,
                    lease_fencing_token=fencing_token
                )
                if not success:
                    logger.warning(f"Executor heartbeat token mismatch for {execution_id}; stopping")
                    heartbeat_stop_event.set()
                    break

        heartbeat_task = asyncio.create_task(heartbeat_loop())

        try:
            final_state = await executor_graph.ainvoke(
                graph_input,
                config={"configurable": {
                    "thread_id": execution_id,
                    "checkpoint_ns": "executor",
                    "lifecycle_check": lifecycle_check,
                    "progress_reporter": progress_reporter,
                    # S1 (odd/tasks/executor-quality-wave-2.md): the execution deadline
                    # feeds the proofread budget check in content_generator; None means
                    # no deadline -> no budget signal -> proofread never budget-skipped.
                    "deadline_at": deadline_at,
                }}
            )

            heartbeat_stop_event.set()
            try:
                await asyncio.wait_for(heartbeat_task, timeout=5.0)
            except asyncio.TimeoutError:
                heartbeat_task.cancel()
                try:
                    await heartbeat_task
                except asyncio.CancelledError:
                    pass

            # S2: a section-boundary stop outranks the graph result. Cancellation
            # finalizes as 'cancelled' (research convention: the state carries the
            # reason; ERROR_CODES has no cancellation code). Deadline finalizes
            # failed via the store's deadline_exceeded mechanism.
            stop_reason = lifecycle_stop["reason"]
            if stop_reason == 'cancelled':
                print(f"[INFO] Executor {execution_id} cancelled at section boundary; finalizing cancelled")
                await _run_sync_call_to_completion(
                    store.finalize_execution,
                    execution_id=execution_id,
                    state='cancelled',
                    fencing_token=fencing_token
                )
                return True, 'cancelled', None
            if stop_reason == 'deadline_exceeded':
                # S3 (odd/tasks/executor-quality-stabilization.md): partial salvage.
                # The deadline latch used to discard everything generated so far
                # (run 14 lost 10 finished sections at 42.5 min with a NULL product).
                # When sections exist, assemble the partial product with
                # assemble_product (reused as-is; its honest outline-completeness
                # validation emits one warning per outline section without content)
                # and finalize the job as succeeded with metadata["salvaged"] = True.
                # With nothing to salvage — or a salvage failure — the current
                # behavior is intact (failed via the store's deadline_exceeded
                # mechanism). Cancellation is untouched: it carries no product.
                partial_sections = final_state.get('sections') or []
                salvaged_product = None
                if partial_sections:
                    try:
                        salvaged = assemble_product({
                            "executor_id": graph_input.get("executor_id"),
                            "spec": final_state.get("spec") or {},
                            "sections": partial_sections,
                            "errors": final_state.get("errors") or [],
                            "warnings": final_state.get("warnings") or [],
                        })
                        salvaged_product = salvaged.get("product")
                        if salvaged_product is not None:
                            salvaged_product.setdefault("metadata", {})["salvaged"] = True
                    except Exception as exc:
                        logger.warning(
                            f"Executor {execution_id}: partial salvage failed; discarding: {exc}"
                        )
                        salvaged_product = None

                if salvaged_product is not None:
                    print(f"[INFO] Executor {execution_id} deadline exceeded at section boundary; salvaged {len(partial_sections)} partial section(s); finalizing succeeded/salvaged")
                    size_bytes = len(json.dumps(salvaged_product).encode('utf-8'))
                    if size_bytes > MAX_RESULT_SIZE_MIB * 1024 * 1024:
                        print(f"[ERROR] Salvaged result size {size_bytes} exceeds {MAX_RESULT_SIZE_MIB} MiB limit")
                        await _run_sync_call_to_completion(
                            store.finalize_execution,
                            execution_id=execution_id,
                            state='failed',
                            error_code='RESULT_TOO_LARGE',
                            error_detail=f"Salvaged result size {size_bytes} bytes exceeds {MAX_RESULT_SIZE_MIB} MiB limit",
                            fencing_token=fencing_token
                        )
                        return False, 'failed', {'error': 'RESULT_TOO_LARGE'}

                    await _run_sync_call_to_completion(
                        store.finalize_execution,
                        execution_id=execution_id,
                        state='succeeded',
                        result_body=salvaged_product,
                        fencing_token=fencing_token
                    )
                    return True, 'succeeded', salvaged_product

                print(f"[INFO] Executor {execution_id} deadline exceeded at section boundary; finalizing failed/deadline_exceeded")
                await _run_sync_call_to_completion(
                    store.finalize_execution,
                    execution_id=execution_id,
                    state='failed',
                    deadline_exceeded=True,
                    fencing_token=fencing_token
                )
                return False, 'failed', None

            graph_status = final_state.get('status')
            product = final_state.get('product')
            errors = final_state.get('errors') or []

            if graph_status == 'succeeded' and isinstance(product, dict):
                result_body = product
                size_bytes = len(json.dumps(result_body).encode('utf-8'))
                if size_bytes > MAX_RESULT_SIZE_MIB * 1024 * 1024:
                    print(f"[ERROR] Executor result size {size_bytes} exceeds {MAX_RESULT_SIZE_MIB} MiB limit")
                    await _run_sync_call_to_completion(
                        store.finalize_execution,
                        execution_id=execution_id,
                        state='failed',
                        error_code='RESULT_TOO_LARGE',
                        error_detail=f"Result size {size_bytes} bytes exceeds {MAX_RESULT_SIZE_MIB} MiB limit",
                        fencing_token=fencing_token
                    )
                    return False, 'failed', {'error': 'RESULT_TOO_LARGE'}

                await _run_sync_call_to_completion(
                    store.finalize_execution,
                    execution_id=execution_id,
                    state='succeeded',
                    result_body=result_body,
                    fencing_token=fencing_token
                )
                return True, 'succeeded', result_body

            # Graph ended non-succeeded (invalid brief or no content generated): honest failure.
            error_code = 'INVALID_REQUEST_BODY' if any('brief' in str(e).lower() for e in errors) else 'EXECUTION_FAILED'
            # S10: persist the graph's own error text (truncated) so the root cause
            # survives post-mortem instead of being lost behind the code alone.
            error_detail = "; ".join(str(e) for e in errors)[:500] or f"Graph ended with status {graph_status!r}"
            print(f"[INFO] Executor {execution_id} ended as {graph_status}; finalizing failed ({error_code})")
            await _run_sync_call_to_completion(
                store.finalize_execution,
                execution_id=execution_id,
                state='failed',
                error_code=error_code,
                error_detail=error_detail,
                fencing_token=fencing_token
            )
            return False, 'failed', None

        except Exception as e:
            heartbeat_stop_event.set()
            try:
                await asyncio.wait_for(heartbeat_task, timeout=2.0)
            except Exception:
                pass
            print(f"[ERROR] Executor graph execution failed for {execution_id}: {e}")
            await _run_sync_call_to_completion(
                store.finalize_execution,
                execution_id=execution_id,
                state='failed',
                error_code='EXECUTION_FAILED',
                error_detail=str(e)[:500],
                fencing_token=fencing_token
            )
            return False, 'failed', None
        finally:
            heartbeat_stop_event.set()
            if not heartbeat_task.done():
                heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass

    except Exception as e:
        print(f"[ERROR] Executor worker task failed for {execution_id}: {e}")
        try:
            await _run_sync_call_to_completion(
                store.finalize_execution,
                execution_id=execution_id,
                state='failed',
                error_code='EXECUTION_RECOVERY_FAILED',
                error_detail=f"Executor worker task failed: {e}"[:500],
                fencing_token=fencing_token
            )
        except Exception as e2:
            print(f"[ERROR] Executor finalize failed for {execution_id}: {e2}")
        return False, 'failed', None


async def _executor_supervisor_loop(app: FastAPI):
    """Supervisor loop for the executor stage (lease-based worker coordination)."""
    store = getattr(app.state, 'executor_execution_store', None)
    if not store:
        return

    executor_graph = getattr(app.state, 'executor_graph', None)

    while True:
        try:
            current_time = datetime.now(timezone.utc)

            result = await _run_sync_call_to_completion(
                store.claim_work,
                current_time=current_time,
                lease_duration_seconds=LEASE_DURATION_SECONDS
            )

            if not result:
                await asyncio.sleep(5)
                continue

            execution_id, fencing_token, prior_state = result
            app.logger.debug(f"Claimed executor {execution_id}: prior_state={prior_state}")

            success, state, result_data = await _bounded_executor_worker_task(
                store, executor_graph, execution_id, fencing_token
            )
            app.logger.debug(f"Executor worker done for {execution_id}: success={success}, state={state}")

        except Exception as e:
            app.logger.error(f"Executor supervisor loop error: {e}")
            await asyncio.sleep(5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Administra los recursos de PostgreSQL y LangGraph."""
    setup_logger(app)

    settings = get_settings()

    if not settings.DATABASE_URL:
        raise RuntimeError("DATABASE_URL no esta configurada.")

    pool = None
    research_checkpoint_pool = None
    try:
        pool, checkpointer = create_database_resources(settings.DATABASE_URL)
        research_checkpoint_pool, research_checkpointer = await create_async_research_resources(
            settings.DATABASE_URL
        )

        app.state.db_pool = pool
        app.state.checkpointer = checkpointer
        app.state.research_checkpoint_pool = research_checkpoint_pool
        app.state.research_checkpointer = research_checkpointer
        app.state.graph = build_graph(checkpointer=checkpointer)
        app.state.research_graph = build_research_graph(checkpointer=research_checkpointer)

        # Initialize research execution store from the synchronous pool (Section 11)
        app.state.research_execution_store = ResearchExecutionStore(pool)

        # Executor stage: in-memory graph (F1) + execution store on the same pool.
        app.state.executor_graph = build_executor_graph()
        app.state.executor_execution_store = ExecutorExecutionStore(pool)

        # Start supervisor loop task (Phase 5 requirement)
        app.state.supervisor_task = asyncio.create_task(_supervisor_loop(app))
        # Start executor supervisor loop task (executor stage).
        app.state.executor_supervisor_task = asyncio.create_task(_executor_supervisor_loop(app))
        yield

    finally:
        if hasattr(app.state, 'supervisor_task') and not app.state.supervisor_task.done():
            app.state.supervisor_task.cancel()
            try:
                await app.state.supervisor_task
            except asyncio.CancelledError:
                pass
        if hasattr(app.state, 'executor_supervisor_task') and not app.state.executor_supervisor_task.done():
            app.state.executor_supervisor_task.cancel()
            try:
                await app.state.executor_supervisor_task
            except asyncio.CancelledError:
                pass
        if research_checkpoint_pool is not None:
            await research_checkpoint_pool.close()
        if pool is not None:
            pool.close()


def setup_logger(app: FastAPI):
    """Set up structured logging for the application."""
    logger = logging.getLogger('agent')
    logger.setLevel(logging.DEBUG)
    handler = logging.StreamHandler()
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    handler.setFormatter(formatter)
    app.logger = logger


app = FastAPI(
    title="Data Agent - AI Service",
    description="Agent responsible for interpreting and executing data processing tasks",
    version="0.1.0",
    lifespan=lifespan
)

# Grafo en memoria para pruebas que no ejecutan el lifespan.
app.state.graph = build_graph()
app.state.research_graph = build_research_graph()
app.state.executor_graph = build_executor_graph()

app.include_router(tasks_router, prefix="/tasks", tags=["Tasks"])


@app.get("/health")
def health_check():
    return {"service": "agent", "status": "healthy"}

# Preserve original /research/run route (not modified for Phase 5)
app.include_router(research_router, prefix="/research", tags=["Research"])
# Contract-v1 durable research executions (POST/GET/DELETE /v1/research-executions).
# Routes carry their full /v1 paths; no prefix here.
app.include_router(research_execution_router, tags=["Research Executions"])
# Executor stage durable executions (POST/GET /v1/executor-executions).
app.include_router(executor_execution_router, tags=["Executor Executions"])
