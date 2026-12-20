# Durable and Recoverable Data Agent Implementation — Design Proposal (T2)

**Status**: Draft design for owner review and authorization.  
**Document type**: Architecture/design proposal (documentation-only).  
**Implementation status**: **No implementation, tests, DB/schema operations, or commits included.** Separate approval required before any code changes.

---

## Recommended Architecture Overview

This proposal recommends an Agent-owned `research_executions` table with PostgreSQL leases for worker coordination, simple in-process supervisor loop for initial deployment, checkpoint-based recovery with safety checks, and 7-day result retention with GET-time 410 enforcement. Three owner-selected design defaults recorded (Section 19): Supervisor en FastAPI for topology, execution_id como thread_id for identity mapping, Rotación coordinada for token rotation. These record design-only preferences; separate explicit authorization required before any implementation or deployment.

---

## 1. Current Architecture (Evidence-Backed)

### Request Flow (Current)
| Path | Line | Behavior |
|------|------|----------|
| `backend/app/api/routes/research_jobs.py` | 36-59 | POST `/research-jobs` creates job with status `submitted`; no Data Agent orchestration or execution tracking |
| `backend/app/services/data_agent_client.py` | 3-28 | Synchronous httpx client (default 60s timeout) calling `/tasks/plan` blocking synchronously; calls `/respond_to_intervention`, `/get_thread_state` |
| `agent/app/main.py` | 14-50 | Lifespan async context creates PostgreSQL pool via `create_database_resources(DATABASE_URL)`, initializes `PostgresSaver`, populates `app.state.research_graph` and `app.state.graph` with checkpointer; in-service graph uses Postgres-backed checkpoints when lifespan runs |
| `agent/app/graph/research/graph.py` | 13-47 | `build_research_graph(checkpointer=None)` defaults to `MemorySaver()` only when checkpointer not passed (test fallback); production graph receives checkpointer from app lifecycle |
| `agent/app/api/routes/research.py` | 4-23 | POST `/research/run` invokes research graph via `ainvoke()` with config `thread_id=request.research_id`, `checkpoint_ns="research"`; returns ResearchResponse synchronously |
| `agent/app/services/database_service.py` | 136-158 | Function `create_database_resources(database_url)` creates ConnectionPool with `autocommit=True`, no explicit transactions in pool config; returns LangGraph `PostgresSaver` after pool.open() |

**Key observations:**
- **No durable public execution resource/result retrieval or registry is present**: POST `/research/run` returns ResearchResponse inline without creating a persistent execution record for external polling, cancellation, or result retention.
- **Production graph checkpoints are not ephemeral when lifespan runs**: `app/main.py` lifespan initializes pool and PostgresSaver; research graph receives checkpointer from lifecycle; PostgreSQL-backed checkpoints may persist report state across process restarts, but this alone does not provide a public execution registry or prove safe whole-execution recovery.
- **MemorySaver fallback only**: `agent/app/graph/research/graph.py`:13-47 shows `MemorySaver()` used only as default when `checkpointer` parameter is None (tests or direct graph instantiation without lifespan). Production deployment passes checkpointer from app state.
- **PostgresSaver owns checkpoint semantics (unverified)**: Pool created with `autocommit=True`; checkpoint transaction behavior is library-owned and not assessed here; must be verified in implementation. New multi-statement registry operations need explicit transactions for correctness.
- **No cancellation support**: No DELETE endpoint; no cooperative cancellation at node boundaries in current API layer.
- **Result retrieval only via inline response**: Report returned synchronously in ResearchResponse; no separate GET endpoint for post-completion result access or retention policies.

---

## 2. Contract v1.0 Invariants (Backend ↔ Data Agent)

Per `docs/project/backend-data-agent-contract.md`, the following are **approved design requirements**:

| Domain | Invariant |
|--------|-----------|
| **Endpoint** | POST `/v1/research-executions` → 202; GET `/v1/research-executions/{execution_id}` → 200/410/404; DELETE `/v1/research-executions/{execution_id}` → 202/200/404 |
| **Authentication** | Service bearer token (32-byte random); separate from user JWT; TLS required |
| **Idempotency** | Required `Idempotency-Key` header (separate from request body); same key+same semantic body+same IDs returns stored execution; same key+different body or different IDs → 409 Conflict. Lookup by `Idempotency-Key` digest; separate `request_digest` (SHA-256 of canonical payload) stored for audit. |
| **State mapping** | Remote accepted follows POST/202; Backend local attempt is prepared before dispatch, transitions to running after remote acceptance; `running` → running confirmed; `succeeded` → atomic finalizer: attempt→succeeded, artifact created, job→review_required (Backend owns ResearchJob status); `failed` → terminal error with agent message; `cancelled` → Backend records cancellation with no artifact; race with completion means completion wins (resource unchanged) |
| **Retention** | Full request/result 7 days after terminal completion (not from creation); compact idempotency tombstone indefinitely; GET returns 410 `EXECUTION_RESULT_EXPIRED` after expiry; same-ID POST must never create new execution. Tombstone retains key digest, IDs, terminal state/error code/timestamps; full request/result body nullable post-purge. |
| **Limits** | Request max 64 KiB UTF-8 (413 before 202); Result max 2 MiB serialized UTF-8 (terminal error if exceeded) |
| **Timeouts** | Default deadline 15m, max 30m; control-plane: connect 3s/pool 2s/read-write 5s; poll schedule 1/2/4/8/15s cap, ±20% jitter; Retry-After cap 30s |
| **Cancellation** | Best-effort cooperative at node boundaries; DELETE returns 202 for nonterminal, 200 for terminal (unchanged); completion wins race |
| **Recovery** | Commit row before 202 via explicit transaction despite autocommit pool; claim work via PostgreSQL lease (60s lease/15s heartbeat); resume from checkpoint if safe with metadata verification; fail `EXECUTION_RECOVERY_FAILED` if unsafe/corrupt/missing. Checkpoint namespace private, not in public contract. |

**Table ownership**: Agent-owned `research_executions` table in existing PostgreSQL DB used by PostgresSaver (separate from Backend DB/schema); no separate idempotency/cancel/tombstone tables.

---

## 3. Execution State and Data Model

### Proposed Table: `research_executions` (table name proposal; schema name unverified)

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `execution_id` | UUID | PRIMARY KEY | Public correlation identity; matches Backend `ResearchJobAttempt.agent_research_id` |
| `job_id` | UUID | NOT NULL, INDEX | Backend ResearchJob ID |
| `attempt_id` | UUID | NOT NULL, INDEX | Backend ResearchJobAttempt ID |
| `idempotency_key_digest` | CHAR(64) | UNIQUE, NOT NULL | SHA-256 of `Idempotency-Key` header value for conflict detection |
| `request_body` | JSONB | — | Full request payload; nullable after purge post-retention expiry |
| `request_digest` | CHAR(64) | INDEX | SHA-256 hex of canonical semantic payload for audit/body comparison |
| `state` | TEXT | NOT NULL, CHECK(state IN ('accepted','running','cancellation_requested','succeeded','failed','cancelled')) | Current execution state |
| `result_body` | JSONB | — | Full result when state = `succeeded`; NULL otherwise; nullable after purge |
| `error_code` | CHAR(32) | INDEX | Terminal error code for tombstone display; retained post-purge |
| `error_body` | JSONB | — | Terminal error object when state = `failed`; NULL otherwise. Sensitive content purged post-retention |
| `created_at` | TIMESTAMPTZ | NOT NULL, DEFAULT NOW() | Request received timestamp |
| `started_at` | TIMESTAMPTZ | — | First work start timestamp (present from `running` onward) |
| `ended_at` | TIMESTAMPTZ | — | Terminal state timestamp (present from terminal states) |
| `deadline_at` | TIMESTAMPTZ | NOT NULL | Absolute deadline; unchanged by retries |
| `cancellation_requested_at` | TIMESTAMPTZ | — | DELETE request received timestamp; when cancellation requested but not confirmed |
| `cancelled_at` | TIMESTAMPTZ | — | Cancellation confirmed timestamp (after agent confirms cancellation completed) |
| `expiry_at` | TIMESTAMPTZ | — | NULL until terminal; equals `ended_at + 7 days` when state terminal; used for 410 enforcement |
| `lease_token` | UUID | — | Current lease owner (worker ID); null if unclaimed |
| `lease_expires_at` | TIMESTAMPTZ | — | Lease expiration timestamp; NULL if no active lease |
| `heartbeat_at` | TIMESTAMPTZ | — | Last heartbeat from worker; NULL if never heartbeated |
| `is_tombstone` | BOOLEAN | NOT NULL, DEFAULT FALSE | Compact tombstone flag for idempotency conflict detection after result expiry; same-row storage |

**Indexes:**
- `CREATE INDEX idx_research_executions_state ON research_executions(state)` — worker claim scan
- `CREATE UNIQUE INDEX idx_research_executions_job_attempt ON research_executions(job_id, attempt_id)` — one execution per attempt
- `CREATE UNIQUE INDEX idx_research_executions_idempotency_key_digest ON research_executions(idempotency_key_digest)` — idempotency key uniqueness
- `CREATE INDEX idx_research_executions_expiry_at ON research_executions(expiry_at) WHERE state IN ('succeeded','failed','cancelled')` — cleanup scan
- `CREATE INDEX idx_research_executions_error_code ON research_executions(error_code)` — tombstone search

**Lifecycle:**
1. **POST accepted**: Insert row with state=`accepted`, `created_at`=NOW(), persist request, idempotency_key_digest, and request_digest. Return 202 + Location header.
2. **Worker claim**: Lease query updates `lease_token` and `lease_expires_at`; transitions state from `accepted` to `running`. Heartbeat every 15s while processing.
3. **Completion**: Write `result_body` or `error_body`, set error_code, `ended_at`, compute `expiry_at=ended_at+7d`, transition to terminal state.
4. **Cleanup sweep**: After terminal expiry, nullify `request_body`, `result_body`, and `error_body`; retain idempotency_key_digest, IDs, error_code, terminal state/timestamps as compact tombstone in same row; set `is_tombstone=true`.

---

## 4. Execution Lifecycle and Flow

### POST `/v1/research-executions` — Creation and Idempotency

**Validation sequence:**
1. **Auth check**: Validate service bearer token (32-byte constant-time comparison); return 401 `UNAUTHORIZED` if invalid.
2. **Payload size ingress enforcement**: Check `Content-Length` header and stream bytes before Pydantic parsing/DB writes; reject >64 KiB with 413 `PAYLOAD_TOO_LARGE`. Absent/false Content-Length cannot bypass limit. Gate test boundary cases.
3. **Schema validation**: Validate all required fields present, types correct (UUIDs RFC 4122, datetime RFC 3339 UTC); reject invalid with 400 `INVALID_REQUEST`.
4. **Idempotency lookup and collision check**: Compute SHA-256 hex digest of `Idempotency-Key` header; query by idempotency_key_digest:
   - If row exists with matching canonical body digest AND matching execution_id, job_id, attempt_id: return same POST replay response as original (identical to contract AC2); caller then GET obtains current state. **Exact replay after deadline**: If existing execution has deadline_at in the past but matches all other fields, return existing response (do not reject; allow Backend to reconcile).
   - If row exists with matching key but different canonical body or different IDs: reject 409 `IDEMPOTENCY_CONFLICT`.
   - On execution_id collision → 409 Conflict.
   - On (job_id, attempt_id) collision with different identity/body/key → 409 Conflict; never return existing record blindly without comparing identities.
5. **Fresh-deadline validation** (new execution only): Validate `deadline_at` is absolute, in the future, and ≤30m from current_time. Reject >30m deadline with 400 `INVALID_REQUEST`. Backend computes default (15m); Agent enforces max bound.
6. **Explicit transaction commit**: Despite autocommit on pool, wrap insert in explicit transaction (`BEGIN` → `INSERT` → `COMMIT`) to ensure durability before returning 202. Implementation: use existing sync ConnectionPool via FastAPI/AnyIO threadpool for SQL execution to avoid blocking async endpoints.

**Idempotency model**: Required `Idempotency-Key` HTTP header (separate from request body digest); same key + same canonical body digest + same IDs → identical POST replay response in every state; caller then GET obtains current state. Same key + changed body or different IDs → 409 Conflict. Query by idempotency_key_digest only; never search by `request_digest` alone. Expired executions on same ID/key create no new execution; contract guarantees GET returns 410 after expiry.

**Response (202):**
```json
{
  "contract_version": "1.0",
  "execution_id": "...",
  "job_id": "...",
  "attempt_id": "...",
  "state": "accepted",
  "created_at": "2030-01-15T17:30:00Z",
  "deadline_at": "2030-01-15T18:30:00Z"
}
```

---

### GET `/v1/research-executions/{execution_id}` — Polling and Expiry

**Query sequence:**
1. **Auth check**: Validate service bearer token; return 401 `UNAUTHORIZED` if invalid.
2. **Row lookup**: SELECT by `execution_id`; return 404 `NOT_FOUND` if missing.
3. **State inspection**:
   - If state terminal (`succeeded`, `failed`, `cancelled`) AND current_time > `expiry_at`: DELETE full `result_body`, `request_body`, and `error_body` (retain metadata, set `is_tombstone=true`), return 410 `EXECUTION_RESULT_EXPIRED`.
   - If non-terminal: proceed with state response.
4. **Response construction**: Return state with present fields (`started_at` from `running`, `ended_at`/`result_body` from terminal).

**Response**: Returns current resource state (state-dependent). GET obtains current state regardless of terminal/non-terminal.

---

### DELETE `/v1/research-executions/{execution_id}` — Cancellation

**Behavior:**
- If state is terminal (`succeeded`, `failed`, `cancelled`): return 200 OK with unchanged resource (cancellation request ignored; completion wins race if already finalized).
- If state non-terminal: update row to set state=`cancellation_requested`, record `cancellation_requested_at`; do NOT set `cancelled_at` or `ended_at`. Return 202 Accepted.

**Worker behavior**: On `state=cancellation_requested`, worker detects at node boundaries; completes current node, then checks termination condition and returns without creating artifact. Worker confirms terminal cancelled state by updating row to `state=cancelled`, setting `cancelled_at` and `ended_at` on successful cancellation completion. If completion has already been finalized, return unchanged terminal resource.

---

## 5. Idempotency and Conflict Rules

| Scenario | Behavior | Response |
|----------|----------|----------|
| Same key + same payload (response loss) | Return existing execution resource with identical `execution_id` and state per contract AC2 | Identical response body; GET obtains current state |
| Same key + different payload | Reject with conflict details | 409 `IDEMPOTENCY_CONFLICT`; includes `existing_execution_id`, `existing_state` in error object |
| POST after result expiry | Never create new execution for same attempt; leave reconciliation-required in Backend | **Proposed response**: 410 `EXECUTION_RESULT_EXPIRED`; compact tombstone persists indefinitely for conflict detection. Contract specifies GET returns 410, not POST. |
| Concurrent POSTs same key | First wins; second returns existing resource or 409 based on payload equality | Same resource or 409 Conflict |

**Canonical payload**: Minified JSON with sorted keys, UTF-8 encoding. Digest = SHA-256 hex.

---

## 6. Durable Results, Size Limits, and Retention

### Result size enforcement
- **Before terminal write**: Serialize result to UTF-8; if >2 MiB, terminate execution with `state=failed`, `error={code:"RESULT_TOO_LARGE"}`. No truncation.
- **After terminal expiry (7d)**: NULLify `result_body`, `request_body`, and `error_body`; retain metadata (`execution_id`, `job_id`, `attempt_id`, timestamps, state) for audit and conflict detection; set `is_tombstone=true` in same row. No cross-row data movement required.

### Retention enforcement
- **Full retention horizon**: 7 days after terminal completion (not 7 days from creation).
- **Expiry check**: Performed on GET (returns 410) AND via periodic cleanup sweep.
- **Cleanup sweep responsibility**: Agent-owned periodic task (see Worker Lifecycle below); NOT lazy-GET-only purge. Ensures enforcement even for unpolled resources.

---

## 7. Lease/Worker Lifecycle and Supervisor Loop

### Lease pattern design (simple DB-backed, recommended default)

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| **Lease duration** | 60s | Long enough for worker restart, short enough to fail quickly on crash |
| **Heartbeat interval** | 15s | Detect stalled workers in <1 minute; matches lease/4 ratio |
| **Claim procedure** | Inside explicit transaction: SELECT eligible row (accepted unclaimed OR running expired-lease) with SKIP LOCKED; assign fresh fencing token and new lease expiry; heartbeat/finalize only if current fencing token still matches on updates |

**Explicit transactions**: Given `autocommit=True` on pool, every registry operation requires explicit BEGIN/COMMIT: acceptance claim heartbeat state transitions cleanup. Isolation level is default (read committed); no serializable isolation selected or recommended.

**Heartbeat step**: Update `heartbeat_at` and `lease_expires_at` every 15s; require current fencing token for all updates.

**No benchmarking claims**: These parameters are recommended defaults based on operational pragmatism; actual values may need tuning after deployment validation.

---

### Initial supervisor topology: In-process worker loop (recommended default)

**Architecture**: Simple async supervisor task in FastAPI app lifespan (`agent/app/main.py`), started alongside HTTP server, coordinating multiple replicas via PostgreSQL leases. No separate worker process required initially.

**Supervisor responsibilities:**
- **Lease-based claim scanning**: Poll `research_executions` for rows with state=`accepted` and no active lease; claim via atomic UPDATE. Supervisor must also reclaim expired running leases, not only accepted rows.
- **Graph execution**: Resume LangGraph from checkpoint (state=`running`) or start fresh (state=`accepted`).
- **Checkpoint persistence**: Use LangGraph `PostgresSaver`; its transaction semantics are library-owned and unverified here; must be verified in implementation.
- **Result finalization**: On completion, update `research_executions.result_body`, set state=`succeeded`, compute `expiry_at`.
- **Cancellation detection**: Check `state=cancellation_requested` at node boundaries; graceful termination without artifact creation.

**Pros**: Minimal infrastructure; leverages existing FastAPI process; simpler deployment.  
**Cons**: Single-process bottleneck if throughput requires horizontal scaling.

**Alternative**: Separate worker process/supervisor loop if later needed for isolation or throughput; not implemented here but presented as option.

---

## 8. Restart/Recovery Policy

### Safe checkpoint resume rules (recommended default)

| Condition | Action |
|-----------|--------|
| **Checkpoint exists** + `thread_id=execution_id` mapping verified, `checkpoint_ns='research'` confirmed (derived private mapping), state = `running` + checkpoint metadata consistent | Resume graph from checkpoint; same private `thread_id`, same node position. |
| **Checkpoint missing** OR **corrupted** OR **state mismatch** (e.g., checkpoint says started, but execution row says accepted) OR **mapping/namespace unprovable via checkpoint API** | Fail with `EXECUTION_RECOVERY_FAILED`; return terminal `failed` state with diagnostic error; do NOT blind replay or create new execution ID. |
| **Checkpoint exists** but requires external context unavailable (e.g., LLM session lost, provider credentials expired) OR **mapping/namespace verification fails** | Fail with `EXECUTION_RECOVERY_FAILED`. |

**Note**: Current recovery policy is unproven; this table describes proposed safe resume rules pending validation.

**Rationale**: Blind resume can corrupt agent state or produce inconsistent results if checkpoint is out of sync with persistent metadata. Fail-closed policy lets Backend reconcile via its own retry logic.

**Node-level replay caveat**: Within an interrupted LangGraph step, side effects may replay (e.g., HTTP calls within a node); exactly-once external calls NOT guaranteed. Document this limitation.

**Verification required before resume**: Checkpoint metadata must include execution identity hash or matching field; verify consistency before resuming. If ambiguous, fail with `EXECUTION_RECOVERY_FAILED`.

---

## 9. Private Checkpoint Identity and Side Channels

- **Private mapping**: Internal LangGraph checkpoint namespace (`checkpoint_ns="research"`) is private; PostgresSaver remains the sole checkpoint store. The execution registry contains no duplicate graph checkpoint snapshot.
- **Prohibition**: Do NOT expose `thread_id`, `checkpoint_ns`, or graph internals in public responses (see AC12 contract requirement). Only include `execution_id` in responses.
- **Tracing**: W3C `traceparent` may be included as diagnostic metadata; separate from business identity.

---

## 10. Cancellation and Deadline Behavior

### Cancellation semantics
- **Cooperative cancellation**: Detection at node boundaries only; no hard kill mid-node.
- **Race condition**: If completion and cancellation both detected in same cycle, **completion wins** — resource unchanged, state=`succeeded`, artifact created per outcome rules.
- **Backend reconciliation**: DELETE returns 202 `cancellation_requested` (non-terminal); Backend records cancellation intent; confirmed remote cancellation triggers `cancelled` terminal state.

### Deadline handling
- **Absolute deadline invariant**: `deadline_at` from original submit unchanged across retries.
- **Deadline exceeded**: Execution transitions to terminal `failed` state with error `{code:"DEADLINE_EXCEEDED", message:"...", retryable:false}`; no partial result unless valid report outcome exists.
- **Poller behavior**: Client respects `Retry-After` header (capped at 30s) or uses bounded exponential backoff (1,2,4,8,15s cap, ±20% jitter).

---

## 11. Transaction Boundaries and Autocommit

### Transaction requirements

Given PostgreSQL pool configured with `autocommit=True` (synchronous `ConnectionPool`):
- **Existing synchronous ConnectionPool configured autocommit=True**: The existing implementation uses this configuration; the transaction semantics of LangGraph PostgresSaver are not assessed here and must be verified in implementation.
- **Multi-statement execution-registry operations need explicit transactions**: Every operation requiring atomicity across multiple rows/tables must wrap in explicit transaction for correctness.

**Implementation recommendation**: Use existing sync `ConnectionPool` via FastAPI/AnyIO threadpool for SQL execution to avoid blocking async endpoints. Pattern:
```python
def execute_claim():
    with pool.connection() as conn:
        with conn.transaction():
            cursor = conn.cursor()
            cursor.execute(claim_query, params)
            return cursor.fetchone()
```

**Alternative (more invasive)**: Conversion to `AsyncConnectionPool` + `AsyncPostgresSaver` requires approval; would unblock native async transaction patterns but adds implementation complexity.

---

## 12. Schema Ownership and Migration Strategy

### Separate from Backend (recommended approach; Agent-owned schema only a proposal)

| Aspect | Recommendation | Rationale |
|--------|----------------|-----------|
| **Schema ownership** | Agent-owned migration; propose `agent` schema but physical schema name unresolved as decision item | Avoid Backend DB schema conflicts; aligns with contract's "Agent-owned table" requirement |
| **Migration tool** | Versioned `psql` SQL script in Agent deployment process; not Alembic, not Backend Flyway/Alembic | Avoid new migration dependency; aligns with minimal-change principle; simple versioning via agent's existing pipeline; separate concerns |
| **Rollout strategy** | Migration run before deployment of API/server changes | Ensure table exists before service expects it; backward compatible: new column additions allowed if optional/defaultable |

**Note**: Do not invent second runtime table for schema versioning; use migration tool metadata instead. One execution table means no additional operational table required.

---

## 13. Configuration and Authentication Handling

### Service bearer token
- **Injection method**: Environment variable outside repository (e.g., `DATA_AGENT_SERVICE_TOKEN`); never committed.
- **Validation**: Constant-time comparison on server; return 401 `UNAUTHORIZED` if invalid/missing.
- **Rotation**: Deployment validation/approval procedure; no 24-hour dual-token window or overlap behavior defined here. Rotation requires coordination between old and new token validity windows; document as TBD pending deployment decision.

### Runtime configuration (recommended)
| Variable | Description | Default | Source |
|----------|-------------|---------|--------|
| `DATA_AGENT_SERVICE_TOKEN` | Service bearer token | Required | Environment variable |
| `DATABASE_URL` | PostgreSQL DSN | — | Environment variable (separate from Backend) |
| `DEFAULT_DEADLINE_MINUTES` | Default research deadline minutes | 15 | Config file/env |
| `MAX_DEADLINE_MINUTES` | Maximum allowed deadline minutes | 30 | Config file/env |
| `REQUEST_MAX_KIB` | Request size limit KiB | 64 | Config file/env |
| `RESULT_MAX_MIB` | Result size limit MiB | 2 | Config file/env |

---

## 14. Observability and Logging

### Structured logging requirements
- **Include**: `execution_id`, `job_id`, `attempt_id`, state transitions, error codes.
- **Exclude**: Full request body/report content, credentials, user PII; log summaries or digests instead.
- **Format**: JSON structured logs with correlation IDs.

### Metrics to collect (recommended)
- Execution state transition counts and durations.
- Latency percentiles for POST, GET, DELETE operations.
- Pool connection count and lease contention events.
- Result size distribution (for capacity planning).

### Tracing
- W3C `traceparent` header support for distributed tracing across Backend/Data Agent boundaries.
- Separate from business identity; not exposed in public responses.

---

## 15. Alternatives Considered (and discarded)

| Alternative | Why Discarded |
|-------------|---------------|
| **Message broker + callback** | Adds infrastructure complexity (broker deployment, consumer endpoints, delivery guarantees); minimal value given polling is acceptable for this use case. |
| **Redis as durable store** | Redundant persistence layer; contract explicitly approves PostgreSQL-only approach; adds operational complexity. |
| **Separate idempotency table** | Contract explicitly rejects separate tables; single `research_executions` with compact tombstone flag preferred for simplicity. |
| **Hard kill cancellation** | Intrusive; breaks node boundaries and may leave agent in inconsistent state; cooperative at node boundaries preserves consistency. |
| **Separate worker process initially** | Not needed for initial deployment; in-process supervisor sufficient; can add later if throughput/isolation requires it. |
| **Blind checkpoint resume without safety checks** | Risk of corrupting agent state or producing inconsistent results; fail-closed with `EXECUTION_RECOVERY_FAILED` preferred for safety. |

---

## 16. Risks and Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| **Checkpoint corruption on restart** | Unassessed (qualitative) | High (inconsistent results) | Fail-closed policy: `EXECUTION_RECOVERY_FAILED` for any ambiguity; no blind resume. |
| **Lease contention under burst restarts** | Unassessed (qualitative) | Medium (delayed execution start) | 60s lease / 15s heartbeat parameters provisional pending validation; tune empirically. |
| **Result size explosion beyond 2 MiB** | Unassessed (qualitative) | Medium (terminal failure, user impact) | Pre-flight size estimation where possible; hard limit enforced with clear error message. |
| **Token leakage in logs/repos** | Unassessed (qualitative) | High (security breach) | Strict secret injection from env outside repo; log audits and pre-commit hooks. |
| **Autocommit partial writes causing inconsistency** | Unassessed (qualitative) | Medium | Enforce explicit transaction boundaries for all critical operations; verify PostgresSaver behavior in implementation. |
| **Polling storms on deployment restart** | Unassessed (qualitative) | Low-Medium (DB load) | Exponential backoff with jitter per contract; Retry-After header support. |
| **Node-level side effect replay** | Possible, unmeasured (documented limitation) | Medium (duplicate external calls) | Document limitation clearly; idempotent external APIs recommended where possible.

---

## 17. Contract and Report Outcomes
Report outcomes (`completed`, `completed_with_warnings`, `insufficient_evidence`) are per `agent/app/nodes/research/report.py` and the approved contract outcome enum. These indicate completed report state, not transport failures or automatic retry triggers; Backend decides mapping from outcome to job handling; no automatic retry from report outcome alone.

---

## 18. Post-Authorization Implementation Validation Gates (NOT RUN)

The following validations are required after implementation authorization is granted. **All gates NOT RUN**; execute only after owner approval and implementation authorization.

| Gate | Domain | Validation Required |
|------|--------|---------------------|
| IG1 | Auth | Service bearer token injection/rotation validated; secret outside repo; constant-time compare confirmed |
| IG2 | Persistence | Table created via versioned migration; PostgresSaver integration verified; lease claim pattern works under restart |
| IG3 | Recovery | Checkpoint-safe recovery under kill/restart verified; `EXECUTION_RECOVERY_FAILED` failure mode tested; blind resume prevented; exactly-once not guaranteed but documented |
| IG4 | Limits | Request 64 KiB and result 2 MiB size boundaries validated with real report-size samples |
| IG5 | Performance/SLO | POST durable 202 p95 ≤2s, GET/DELETE p95 ≤500ms targets validated in staging; operational values confirmed |
| IG6 | Cancellation/Outcome | Best-effort cooperative cancellation at node boundaries tested; completion-wins race semantics confirmed; outcome thresholds verified |
| IG7 | Transaction safety | Autocommit=pool scenario explicit transaction boundaries verified; no partial writes on failure |
| IG8 | Expiry enforcement | 7-day retention sweep test (periodic cleanup, not lazy-GET-only); GET-time 410 after expiry confirmed for unpolled resources |

**Note**: **ALL GATES LISTED AS NOT RUN**. These are post-authorization implementation validation checks to validate design assumptions, not pre-implementation blockers.

---

## 19. Owner Decisions and Contract-Fixed Requirements

### A. Owner-selected design choices (no longer pending)

The following items were selected by the owner in the interactive questionnaire. These are **design-only selections** that record architectural preferences; they do not authorize implementation, migrations, tests, database changes, deployment, or commits. Explicit separate authorization required before any implementation proceeds.

#### Initial worker topology (selected design option)
- **Question**: Deploy simple in-process FastAPI supervisor loop, or separate worker process/supervisor loop initially?
- **Selected by owner** (design-only): Supervisor en FastAPI (recomendada) — in-process lifespan supervisor with PostgreSQL leases.
- **Rationale selected**: Minimal infrastructure; sufficient for initial throughput; aligns with "simple solutions first" principle.
- **Tradeoffs recorded**: Single-process bottleneck under high load; separate worker later if throughput requires it.
- **Boundary**: This selection records design preference; does not authorize implementation or deployment.

#### Private checkpoint identity mapping (selected design option, not contract-specified)
- **Question**: What private LangGraph identity mapping to use? Contract does not specify execution_id→thread_id or namespace details.
- **Selected by owner** (design-only): `execution_id como thread_id` (recomendada) — private LangGraph `thread_id` equals `execution_id`; fixed private `checkpoint_ns='research'`; never expose internals publicly.
- **Rationale**: Maintains separation between public contract IDs and internal tracking; avoids accidental exposure of implementation details to clients or logs.
- **Tradeoffs**: Assumes execution_id uniqueness aligns with thread identity semantics; unproven against edge cases.
- **Boundary**: This selection records design preference; implementation requires validation during actual development, does not authorize deployment.

#### Service-token rotation overlap procedure (selected design option)
- **Question**: How to handle token rotation? Define explicit overlap window or rely on manual coordination?
- **Selected by owner** (design-only): `Rotación coordinada` (recomendada) — one active token with coordinated deployment, no dual-token overlap window.
- **Rationale**: Keeps design simple; rotation procedure remains deployment validation/approval as contract states.
- **Tradeoffs**: Requires operational discipline during rotation; potential service interruption if overlap mistimed.
- **Boundary**: This selection records design preference; does not authorize implementation or deployment.

### B. Contract-fixed implementation requirements (not open owner decisions)

Stage 2 approved contract v1.0 fixes these constraints; they are implementation obligations, not pending approvals:

| Requirement | Contract specification |
|-------------|----------------------|
| **Agent table ownership and migration responsibility** | Agent owns `research_executions`; Agent team executes migration |
| **60s lease / 15s heartbeat values** | Explicit Stage 2 contract specification; recommended defaults are contract-fixed |
| **Explicit transaction correctness** | All critical operations must wrap in explicit BEGIN/COMMIT for atomicity |
| **Safe-resume / fail-closed recovery policy** | Resume only when checkpoint metadata matches execution row and all safety checks pass; otherwise fail with `EXECUTION_RECOVERY_FAILED` |
| **Periodic cleanup sweep (7-day retention)** | Seven-day post-terminal retention required; GET-time 410 enforcement mandated |
| **Documentation-only authorization boundary** | No implementation, tests, DB schema operations, or commits included in this proposal |

Notes on contract-fixed items:
- Table ownership is not an open question; deployment sequence/pipeline coordination is implementation-time validation, not owner decision
- Lease/heartbeat baseline is mandated though may need tuning under specific workloads
- Explicit transaction verification required at implementation; autocommit per-statement leaves partial writes on failure without it
- Safe-resume contract-mandated; blind resume forbidden; not an open choice
- Cleanup enforcement itself is contract-fixed; implementation approach can be Agent-owned task in supervisor loop or equivalent bounded cron-like scheduler, recommended under selected topology
- Documentation-only status requires separate explicit approval before any code changes

### C. Implementation-time validation items (not owner decisions)

The following require validation during implementation but are not open approval questions:

| Item | Validation requirement |
|------|------------------------|
| **Physical schema namespace** | Confirm Agent-owned namespace implementation (schema name decision at deployment time) |
| **Deployment migration pipeline coordination** | Confirm sequence: migration before API changes; backward compatible column additions allowed if optional/defaultable |
| **Service token injection and validation** | Environment variable outside repository; constant-time comparison confirmed |

---

## 20. Summary of Changes from Current State

| Area | Current Behavior | Proposed Behavior |
|------|------------------|-------------------|
| Execution tracking | No public execution registry; inline graph execution without durable state machine | `research_executions` table with durable state machine |
| Checkpoint persistence | PostgreSQL-backed via lifespan (PostgresSaver); checkpoints persist across process restarts but no public execution registry | PostgresSaver via lifecycle; explicit transaction boundaries for execution-registry operations |
| Autocommit behavior | Pool configured autocommit=True; PostgresSaver owns its transaction semantics (unverified here) | Explicit transactions for multi-statement registry operations; new code must verify transaction behavior |
| Worker topology | Inline graph execution without supervisor/lease coordination | In-process supervisor loop with PostgreSQL lease claim |
| Idempotency | No explicit contract Idempotency-Key or durable execution dedupe | Digest-based check; 409 on conflict; same response on replay |
| Cancellation | No DELETE endpoint; no cooperative cancellation support | DELETE endpoint; cooperative at node boundaries; completion wins race |
| Result durability | No public result retrieval/retention endpoint or execution resource | Durable JSONB storage; 7-day retention; tombstone flag after expiry |
| Expiry enforcement | No systematic enforcement; relies on unpolled GET only | Periodic cleanup sweep + GET-time 410 enforcement |
| Recovery policy | Unproven/undefined (no documented recovery policy); not known blind replay | Safe-resume with metadata checks; fail-closed on ambiguity

---

## 21. Conclusion and Evidence Summary

**Scope coverage**: This proposal addresses S1-S4 per T2 task: architecture analysis, contract v1.0 respect, documentation-only design, risk identification, and owner decision items.

**Path coverage**:
- **S1 (Architecture analysis)**: `backend/app/api/routes/research_jobs.py`:36-59, `backend/app/services/data_agent_client.py`:3-28, `agent/app/api/routes/research.py`:4-23, `agent/app/main.py`:14-50, `agent/app/graph/research/graph.py`:13-47, `agent/app/services/database_service.py`:136-158.
- **S2 (Contract respect)**: All design decisions derive from approved contract v1.0 invariants; no unauthorized schema or behavior changes proposed.
- **S3 (No implementation)**: This is a document-only proposal; no source edits, DB operations, migrations, or commits included.
- **S4 (Documentation + risks + approval items)**: Comprehensive risk analysis provided; owner-selected design choices recorded in Section 19; all designs now documented with design selections made. No open design-choice approvals pending. Implementation remains separately unauthorized and all validation gates remain NOT RUN.

**Design selections recorded**: Owner selected (1) Supervisor en FastAPI for initial topology, (2) execution_id como thread_id with fixed private checkpoint_ns='research' for identity mapping, (3) Rotación coordinada for token rotation. These record design-only preferences; separate explicit authorization required before any implementation proceeds.

**Current state facts documented**: Production lifespan creates PostgreSQL pool and PostgresSaver (`agent/app/main.py`:14-50); MemorySaver only builder fallback when checkpointer not passed; No durable public execution registry/poll/result resource despite checkpoint persistence to PostgresSaver when lifespan runs; no cancellation support or public result retrieval/retention endpoint.

**Design status**: Three owner-selected design choices recorded in Section 19; no open design-choice approvals remain in this proposal. Implementation remains separately unauthorized: separate explicit approval required before any implementation, deployment, database changes, migrations, tests, or commits proceed. All validation gates (IG1-IG8) remain NOT RUN pending owner authorization for implementation.

**Validation gates**: All 8 post-authorization validation gates (IG1-IG8) listed as NOT RUN; separate validation required after owner approval and before any code changes.

---

**Document end.** This design proposal is ready for owner review and authorization decisions. **No implementation included**; separate approval required before proceeding with any source changes, database operations, tests, or commits.
