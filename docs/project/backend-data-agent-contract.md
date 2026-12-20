# Backend ↔ Data Agent Contract Design (v1.0 Approved Design)
**Risk**: none (documentation-only; no behavior/shared code changes)  
**Status**: v1.0 design decisions approved; implementation separately unauthorized. This approval is for the design specification only and does NOT authorize source-code integration, schema execution, database mutation, tests, or commits.

---

## Decision Summary

The contract specifies a RESTful JSON resource API with 202 acceptance, polling via GET, and best-effort cancellation via DELETE. No callbacks, message broker, or generalized plugin registry. This requires substantial additions for durable execution tracking, idempotency records, and async resource endpoints; this requires separate approval before implementation.

## Verified Current-State Facts

| Path | Line | Fact |
|------|------|------|
| `backend/app/api/routes/research_jobs.py` | 36-59 | POST /research-jobs submits ResearchJob, no Data Agent call, creates job with status `submitted`, maps repository response to client format. No attempts/orchestration/hashing/queue. |
| `backend/app/services/data_agent_client.py` | 3-28 | Synchronous httpx client with default 60s timeout. Methods: `create_plan()`, `respond_to_intervention()`, `get_thread_state()`. Currently calls `/tasks/plan` POST blocking synchronously. |
| `agent/app/api/routes/research.py` | 4-23 | POST /research/run invokes LangGraph graph inline via `ainvoke()` with thread_id/checkpoint_ns config. Returns ResearchResponse containing report or errors. Synchronous await pattern. |
| `agent/app/schemas/research.py` | 5-51 | ResearchRequest: research_id, thread_id, market (2-200), target_segment (2-200), objective (5-1000), geography (optional max 120), language default es, max_results_per_query (1-10 default 5). ResearchReport with status enum completed/completed_with_warnings/insufficient_evidence. |
| `backend/app/schemas/research_job.py` | 5-64, 89-127 | RESEARCH_JOB_ATTEMPT_STATUSES: prepared/running/outcome_unknown/succeeded/failed. attempt_no (positive integer), agent_research_id (unique globally across attempts), request_digest (64-hex). ResearchJobAttemptResponse includes attempt_id UUID, job_id UUID, attempt_no, agent_research_id string, status, timestamps, error_message. |
| `backend/app/repositories/research_job_repository.py` | 20-39, 588-744 | Unique agent_research_id enforced per row. atomic_finalize_attempt_result: CAS checks for attempt (running/outcome_unknown), job (researching/reconciliation_required), same-job validation via JOIN, create artifact version, update current_version to review_required. One decision per artifact_version_id unique constraint. |

---

## Contract Specification v1.0

### HTTP Interface

| Method | Endpoint | Status | Description |
|--------|----------|--------|-------------|
| POST | `/v1/research-executions` | 202 Accepted + `Location: /v1/research-executions/{execution_id}` | Start new research execution |
| GET | `/v1/research-executions/{execution_id}` | 200 OK (current state/result) / **410 Gone** (`EXECUTION_RESULT_EXPIRED` after full-result retention) / 404 Not Found | Poll current state and metadata |
| DELETE | `/v1/research-executions/{execution_id}` | 202 Accepted (cancellation_requested, nonterminal) / 200 OK (existing terminal resource unchanged) / 404 Not Found | Request best-effort cancellation; if execution already terminal, returns unchanged current resource

**Transport**: HTTP/1.1 or HTTP/2, JSON over `Content-Type: application/json`.  
**Versioning**: Major version in path (`/v1`). Field additions and error codes additive and backward compatible; breaking changes require `/v2`.

### Request Schema (POST body)

```json
{
  "contract_version": "1.0",
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "attempt_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
  "execution_id": "6ba7b811-9dad-11d1-80b4-00c04fd430c8",
  "deadline_at": "2030-01-15T18:30:00Z",
  "market": "fintech-southamer",
  "target_segment": "millennial-urban-users",
  "objective": "Identify top 3 barriers to adoption among users aged 25-40 in the fintech sector.",
  "geography": "Argentina-Uruguay",
  "language": "es",
  "max_results_per_query": 5
}
```

| Field | Type | Constraint | Required | Notes |
|-------|------|------------|----------|-------|
| `contract_version` | string | Must be `"1.0"` | Yes | Diagnostic; unknown enum values rejected |
| `job_id` | uuid | RFC 4122 | Yes | Backend ResearchJob ID |
| `attempt_id` | uuid | RFC 4122 | Yes | Backend ResearchJobAttempt ID |
| `execution_id` | uuid | RFC 4122 | Yes | Backend-generated public correlation identity; stored in Backend's `ResearchJobAttempt.agent_research_id`. Data Agent's durable execution registry keyed by `execution_id`. One execution per attempt. |
| `deadline_at` | string | RFC 3339 UTC absolute datetime | Yes | Absolute deadline; unchanged by retries. Replay of same key/body works even if now in the past (returns existing resource).
| `market` | string | length 2-200 | Yes | |
| `target_segment` | string | length 2-200 | Yes | |
| `objective` | string | length 5-1000 | Yes | |
| `geography` | string | max 120 chars | No | Optional |
| `language` | string | default `"es"` | No | Language code |
| `max_results_per_query` | integer | range 1-10, default 5 | No | |

**Idempotency & ID Lifecycle**: Backend generates and persists `job_id`, `attempt_id`, `execution_id` once before POST. Replay of the same key and exact semantic body must work even if `deadline_at` is now in the past, returning the existing resource; only a genuinely new execution rejects an already-expired deadline. Data Agent's durable execution registry keyed by `execution_id`; on retention horizon expiry, Backend must not silently create a new execution for that same attempt—leave it reconciliation-required/needs operator policy.

### Response Schemas

#### Accepted (202)
```json
{
  "contract_version": "1.0",
  "execution_id": "6ba7b811-9dad-11d1-80b4-00c04fd430c8",
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "attempt_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
  "state": "accepted",
  "created_at": "2030-01-15T17:30:00Z",
  "deadline_at": "2030-01-15T18:30:00Z"
}
```

#### Poll Result (200) - States & Tracing

| state | description |
|-------|-------------|
| `accepted` | Received, queued, not yet started |
| `running` | Actively executing research |
| `cancellation_requested` | Cancellation requested but not completed |
| `succeeded` | Research completed successfully; includes `result` object |
| `failed` | Terminal failure (deadline/capacity/unrecoverable error); no `result` |
| `cancelled` | Confirmed remote cancellation; terminal |

**Poll response fields**: The resource always includes `contract_version`, `execution_id`, `job_id`, `attempt_id`, `state`, `created_at`, and `deadline_at`. Timestamps `started_at` and `ended_at` are present when the state reaches those phases; `started_at` is present from `running` onward, `ended_at` is present for terminal states (`succeeded`, `failed`, `cancelled`). Optional W3C `traceparent` may be included as tracing metadata (not business identity); separate `thread_id`/checkpoint IDs prohibited in public responses.

```json
{
  "contract_version": "1.0",
  "execution_id": "6ba7b811-9dad-11d1-80b4-00c04fd430c8",
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "attempt_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
  "state": "succeeded",
  "created_at": "2030-01-15T17:30:00Z",
  "deadline_at": "2030-01-15T18:30:00Z",
  "started_at": "2030-01-15T17:30:05Z",
  "ended_at": "2030-01-15T17:45:22Z",
  "result": {
    "outcome": "completed",
    "market": "fintech-southamer",
    "target_segment": "millennial-urban-users",
    "objective": "Identify top 3 barriers to adoption among users aged 25-40 in the fintech sector.",
    "executive_summary": "Fintech adoption barriers primarily include regulatory uncertainty, limited digital literacy, and trust deficits. Recommendations prioritize phased compliance frameworks and user education programs.",
    "evidence_count": 15,
    "scores": [
      {"criterion": "relevance", "score": 8.2, "rationale": "Sources closely aligned with research objective.", "evidence_count": 12},
      {"criterion": "completeness", "score": 7.0, "rationale": "Coverage adequate but gaps in Uruguay segment.", "evidence_count": 8}
    ],
    "findings": [
      "Regulatory uncertainty is the primary barrier to adoption among users aged 25-40.",
      "Trust deficits correlate strongly with prior negative banking experiences.",
      "Digital literacy gaps limit feature utilization even after account opening."
    ],
    "limitations": [
      "Limited data on rural segments outside urban centers.",
      "Survey sample size constrained to 500 respondents."
    ],
    "evidence": [
      {
        "area": "demand",
        "source": "industry-report-2024",
        "url": "https://example.com/report",
        "title": "South America Fintech Trends 2024",
        "observation": "Regulatory uncertainty identified as primary adoption barrier in interview data.",
        "collected_at": "2030-01-10T12:00:00Z",
        "confidence": "high"
      }
    ]
  }
}
```

**Outcome enum**: `completed` | `completed_with_warnings` | `insufficient_evidence`. Outcome is independent of execution state; `insufficient_evidence` indicates completed report with warnings, not an automatic retry trigger. Backend chooses job/result handling for each outcome.

#### Error Response (RFC 9457 Profile)

```json
{
  "type": "https://api.example.com/errors/invalid-request",
  "title": "Invalid Request",
  "status": 400,
  "detail": "Field 'objective' must be at least 5 characters.",
  "instance": "/v1/research-executions",
  "code": "INVALID_REQUEST",
  "retryable": false,
  "retry_after_seconds": null
}
```

**Extension fields**: `code` (stable error code), `retryable` (boolean advisory only), `retry_after_seconds` (integer or null).

### Error Codes (selected)

| code | title | status | retryable | scenario |
|------|-------|--------|-----------|----------|
| `INVALID_REQUEST` | Invalid Request | 400 | no | Validation failure, schema mismatch |
| `UNSUPPORTED_CONTRACT_VERSION` | Unsupported Version | 400 | no | `contract_version` not `"1.0"` |
| `PAYLOAD_TOO_LARGE` | Payload Too Large | 413 | no | Request exceeds configured max size (request-only) |
| `UNAUTHORIZED` | Unauthorized | 401 | no | Missing/invalid service auth |
| `FORBIDDEN` | Forbidden | 403 | no | Insufficient permissions |
| `IDEMPOTENCY_CONFLICT` | Idempotency Conflict | 409 | no | Same key+different payload |
| `NOT_FOUND` | Not Found | 404 | no | Execution ID not found |
| `CAPACITY_UNAVAILABLE` | Capacity Unavailable | 503 | yes | Temporary overload, retry later |
| `RATE_LIMITED` | Rate Limited | 429 | yes | Too many requests |
| `RESULT_TOO_LARGE` | Result Too Large | depends | no | Result exceeds configured max size (resource-level terminal error) |
| `EXECUTION_FAILED` | Execution Failed | depends | no | Research execution failed; resource-level terminal code |
| `DEADLINE_EXCEEDED` | Deadline Exceeded | depends | no | Deadline exceeded for accepted execution; resource-level terminal code, not HTTP transport timeout |
| `EXECUTION_RESULT_EXPIRED` | Execution Result Expired | 410 | no | Full result retention horizon exceeded; same-ID POST must never create a new execution

### Example: Terminal Failure (DEADLINE_EXCEEDED)

```json
{
  "contract_version": "1.0",
  "execution_id": "6ba7b811-9dad-11d1-80b4-00c04fd430c8",
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "attempt_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
  "state": "failed",
  "created_at": "2030-01-15T17:30:00Z",
  "deadline_at": "2030-01-15T18:30:00Z",
  "started_at": "2030-01-15T17:30:05Z",
  "ended_at": "2030-01-15T19:00:00Z",
  "error": {
    "code": "DEADLINE_EXCEEDED",
    "message": "Execution deadline_at was 2030-01-15T18:30:00Z and exceeded.",
    "retryable": false
  }
}
```

### Example: Result Too Large (Resource-Level Terminal Error)

```json
{
  "contract_version": "1.0",
  "execution_id": "6ba7b811-9dad-11d1-80b4-00c04fd430c8",
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "attempt_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
  "state": "failed",
  "created_at": "2030-01-15T17:30:00Z",
  "deadline_at": "2030-01-15T18:30:00Z",
  "started_at": "2030-01-15T17:30:05Z",
  "ended_at": "2030-01-15T19:00:00Z",
  "error": {
    "code": "RESULT_TOO_LARGE",
    "message": "Research result exceeds configured maximum size.",
    "retryable": false
  }
}
```

### Example: DELETE Cancellation (202, nonterminal execution)

```json
{
  "contract_version": "1.0",
  "execution_id": "6ba7b811-9dad-11d1-80b4-00c04fd430c8",
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "attempt_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
  "state": "cancellation_requested",
  "created_at": "2030-01-15T17:30:00Z",
  "deadline_at": "2030-01-15T18:30:00Z",
  "started_at": "2030-01-15T17:30:05Z"
}
```

### Example: DELETE on Terminal Resource (200 OK, unchanged)

```json
{
  "contract_version": "1.0",
  "execution_id": "6ba7b811-9dad-11d1-80b4-00c04fd430c8",
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "attempt_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
  "state": "succeeded",
  "created_at": "2030-01-15T17:30:00Z",
  "deadline_at": "2030-01-15T18:30:00Z",
  "started_at": "2030-01-15T17:30:05Z",
  "ended_at": "2030-01-15T17:45:22Z",
  "result": {
    "outcome": "completed",
    "market": "fintech-southamer",
    "target_segment": "millennial-urban-users",
    "objective": "Identify top 3 barriers to adoption among users aged 25-40 in the fintech sector.",
    "executive_summary": "Fintech adoption barriers primarily include regulatory uncertainty, limited digital literacy, and trust deficits. Recommendations prioritize phased compliance frameworks and user education programs.",
    "evidence_count": 15,
    "scores": [
      {"criterion": "relevance", "score": 8.2, "rationale": "Sources closely aligned with research objective.", "evidence_count": 12},
      {"criterion": "completeness", "score": 7.0, "rationale": "Coverage adequate but gaps in Uruguay segment.", "evidence_count": 8}
    ],
    "findings": [
      "Regulatory uncertainty is the primary barrier to adoption among users aged 25-40.",
      "Trust deficits correlate strongly with prior negative banking experiences.",
      "Digital literacy gaps limit feature utilization even after account opening."
    ],
    "limitations": [
      "Limited data on rural segments outside urban centers.",
      "Survey sample size constrained to 500 respondents."
    ],
    "evidence": [
      {
        "area": "demand",
        "source": "industry-report-2024",
        "url": "https://example.com/report",
        "title": "South America Fintech Trends 2024",
        "observation": "Regulatory uncertainty identified as primary adoption barrier in interview data.",
        "collected_at": "2030-01-10T12:00:00Z",
        "confidence": "high"
      }
    ]
  }
}
```

### Example: Idempotency Conflict (409)

```json
{
  "type": "https://api.example.com/errors/idempotency-conflict",
  "title": "Idempotency Conflict",
  "status": 409,
  "detail": "Execution with Idempotency-Key already exists.",
  "instance": "/v1/research-executions",
  "code": "IDEMPOTENCY_CONFLICT",
  "retryable": false,
  "retry_after_seconds": null,
  "existing_execution_id": "6ba7b811-9dad-11d1-80b4-00c04fd430c8",
  "existing_state": "succeeded"
}
```

### Example: Execution Result Expired (410)

```json
{
  "type": "https://api.example.com/errors/execution-result-expired",
  "title": "Execution Result Expired",
  "status": 410,
  "detail": "Full result retention horizon has expired for execution_id=6ba7b811-9dad-11d1-80b4-00c04fd430c8.",
  "instance": "/v1/research-executions/6ba7b811-9dad-11d1-80b4-00c04fd430c8",
  "code": "EXECUTION_RESULT_EXPIRED",
  "retryable": false,
  "retry_after_seconds": null
}
```

---

## State Catalog & Lifecycle Mapping

### Remote Execution States (Data Agent) to Backend Mapping

| state | Backend mapping | transition triggers |
|-------|-----------------|---------------------|
| `accepted` | `prepared` is before dispatch; confirmed remote accepted means Backend moves local attempt to `running` | POST accepted, agent begins scheduling |
| `running` | attempt `running` confirmed | First active work starts |
| `cancellation_requested` | (diagnostic); Backend tracks cancellation intent | DELETE received |
| `succeeded` | atomic finalizer: attempt → `succeeded`, artifact created, job → `review_required`; only Backend owns ResearchJob status | Research completes successfully |
| `failed` | attempt → `failed`; includes `error_message` from Data Agent | Deadline/capacity/unrecoverable error |
| `cancelled` | Backend records confirmed cancellation with no artifact; race with completion means completion wins (resource unchanged) | Agent confirms cancellation completed |

**Timeout/Error Domain Clarification**:

**Transport timeout**: HTTP-level transport timeout is ambiguous and drives `outcome_unknown` recovery. Backend marks attempt `outcome_unknown`; on retry with same `Idempotency-Key` replay same execution payload with same `execution_id`. Never create a new ID.

**Deadline exceeded**: An accepted execution's deadline_exceeded is a terminal resource state `failed` with `DEADLINE_EXCEEDED` code (resource-level, not HTTP transport timeout). The poll resource returns `state: failed` with a simple error object `{code, message, retryable}`. Keep RFC 9457 HTTP Problem Details catalog for synchronous API errors only.

**Polling strategy**: Respect `Retry-After` header when present (capped at 30s); otherwise bounded exponential backoff with jitter: initial values 1, 2, 4, 8, 15s cap, ±20% jitter. Absolute deadline unchanged by retries. Mark all proposed operational values provisional pending staging validation.

---

## Idempotency & Recovery Rules

1. **Same key + same canonical semantic payload** → Same execution/resource; Data Agent's durable registry keyed by `execution_id` returns stored state/result. Backend's `ResearchJobAttempt.agent_research_id` stores the `execution_id`.
2. **Same key + different payload** → **409 Conflict**; Backend receives stable error with details of existing execution.
3. **Retry after ambiguous POST timeout** → Mark attempt `outcome_unknown`, query same `execution_id`/key, never create new ID.
4. **Deadline enforcement** → On deadline_exceeded, Data Agent returns terminal failed/deadline error; do not fabricate partial result unless valid report outcome exists. **Default 15m, max 30m**; absolute `deadline_at` from original submit remains stable.
5. **Retention horizon expiry** → Full result retention horizon exceeded: GET returns 410 `EXECUTION_RESULT_EXPIRED`; same-ID POST must never create a new execution—Backend must reconcile (leave reconciliation-required/needs operator policy). Compact idempotency tombstone persists indefinitely for conflict detection.
6. **Startup/recovery semantics**: Commit Agent execution row to `research_executions` using explicit transaction despite pool autocommit setting before returning 202. Claim work via PostgreSQL lease pattern (60s lease / 15s heartbeat). On restart, requeue accepted; resume running from same LangGraph checkpoint with same private thread mapping if safe; if unsafe/corrupt/missing, fail as `EXECUTION_RECOVERY_FAILED` and let Backend reconcile; no blind re-execution/new ID. Exactly-once external calls not guaranteed.

---

## Versioning & Observability

- Major version via path (`/v1`); `contract_version` field for diagnostics.
- Additive optional fields and new error codes backward compatible.
- Breaking changes to field semantics, required fields, or status values require `/v2`.
- Unknown JSON object fields after known-field validation are ignored (forward compatibility).
- Include trace/correlation IDs in responses; redacted structured logging. No full request/report/credentials in normal logs.

---

## Normative Contract Requirements (Approved Baseline Pending Validation)

### Authentication
- **Header**: `Authorization: Bearer <service_token>` using the dedicated 32-byte random service bearer token, separate from user JWT.
- **Secret handling**: Backend and Data Agent receive the same `DATA_AGENT_SERVICE_BEARER_TOKEN` through environment injection outside the repo; never commit or log it. TLS is required in deployment.
- **Validation**: Constant-time comparison on server; 401 `UNAUTHORIZED` when missing/invalid.

### Payload Limits
- **Request size**: Max 64 KiB UTF-8; oversized request rejected with 413 `PAYLOAD_TOO_LARGE` before durable acceptance (before returning 202).
- **Result size**: Max 2 MiB serialized UTF-8; oversized result terminates execution with terminal `RESULT_TOO_LARGE` (no truncation).
- **Idempotency-Key stability**: POST requires `Idempotency-Key` header. Backend reuses identical key across retries when semantic body and `execution_id` are unchanged; Data Agent returns the existing resource for exact replay and 409 for changed semantic body under the same key.

### Timing & Control Plane
- **Deadline**: Default 15 minutes, maximum 30 minutes; absolute `deadline_at` from original submit remains unchanged across retries.
- **Control-plane timeouts**: Connect 3s / pool 2s / read-write 5s.
- **Poll schedule**: Exponential backoff with jitter: 1, 2, 4, 8, 15 seconds cap; ±20% jitter; `Retry-After` header capped at 30 seconds when present.
- **Operational targets (provisional)**: POST durable 202 p95 ≤2s; GET/DELETE p95 ≤500ms. No completion SLO until measured. Mark all proposed operational values provisional pending staging validation.

---

## Acceptance Criteria & Test Matrix (Planned)

| ID | Scenario | Expected Result |
|----|----------|-----------------|
| AC1 | Valid POST with all required fields, real UUIDs | 202 + Location header; execution created with `accepted` state |
| AC2 | Duplicate POST same Idempotency-Key same body (response-loss recovery same id) | Same execution returned, no new creation; identical response with same execution_id |
| AC3 | Duplicate POST different body same key (key/body conflict) | 409 Conflict with `existing_execution_id`, `existing_state` in error object |
| AC4 | Poll before started (before running) | 200 with state `accepted` or `running` |
| AC5 | Successful completion | 200 with state `succeeded` and valid `result` matching ResearchReport schema |
| AC6 | Deadline exceeded during execution | Terminal failed state with `DEADLINE_EXCEEDED` resource-level error code; resource returns `state: failed` with simple `{code, message, retryable}` object; no partial result unless valid outcome exists |
| AC7 | Cancel mid-execution (race) | Nonterminal execution: DELETE returns 202 with state `cancellation_requested`; terminal execution: DELETE returns 200 with unchanged resource; if completion races, completion wins (state `succeeded` preserved); Backend records cancellation only on confirmed remote cancelled |
| AC8 | Unknown execution_id GET | 404 Not Found |
| AC9 | Transport timeout retry (response-loss recovery same id) | Replay same execution_id/key via polling; never new ID; Backend marks attempt `outcome_unknown` |
| AC10 | Capacity unavailable | 503 with `CAPACITY_UNAVAILABLE` code and `retry_after_seconds` advisory |
| AC11 | Schema compatibility test (v1.0 + optional field) | Unknown fields ignored after known-field validation; accepted without rejection |
| AC12 | Internal state leakage check | Poll response contains no LangGraph state, thread_id, checkpoint namespace, graph node details, or Backend internal job/attempt state beyond execution resource fields |
| AC13 | Request and result size limits | 413 `PAYLOAD_TOO_LARGE` when request >64 KiB UTF-8 before acceptance; terminal `RESULT_TOO_LARGE` when result >2 MiB serialized UTF-8 |
| AC14 | Unsupported contract version | 400 `UNSUPPORTED_CONTRACT_VERSION` for `contract_version: "2.0"` or missing field |
| AC15 | Process restart/recovery with same execution_id | Replay after controlled shutdown returns stored state/result via same `execution_id`; no blind redrive; checkpoint mapping preserved if safe |
| AC16 | 7-day result expiry / tombstone / 410 | After full retention horizon expires: GET returns 410 `EXECUTION_RESULT_EXPIRED`; compact idempotency tombstone persists indefinitely for conflict detection on same-ID POST |
| AC17 | Service bearer token auth validation | Request rejected with 401 `UNAUTHORIZED` when service bearer token missing/invalid; 32-byte random token separate from user JWT |

---

## Alternatives Considered

1. **Synchronous long-running POST** (current style) — Simple but subject to transport ambiguity/blocking; unclear if timeout = terminal failure or retry opportunity.
2. **Message broker + async callback** — Adds infrastructure/operations complexity; requires broker deployment, consumer endpoints, delivery guarantees.
- **HTTP asynchronous durable** — RESTful polling with clear semantics; separates scheduling from execution; explicit deadline handling; minimal infra dependencies; prepares for future Execution Agent via provider-neutral protocol.

---

## Approved Decision Record (v1.0 — five domains)

### Auth
- **Decision**: Dedicated 32-byte random service bearer token, separate from user JWT.
- **Why**: No identity provider/PKI present; need constant-time compare and secret rotation.
- **Where**: `DATA_AGENT_SERVICE_BEARER_TOKEN` is injected into both Backend and Data Agent outside the repo; never committed or logged. TLS is required in deployment.
- **Alternatives discarded**: mTLS/certs (no PKI), API keys in code or env in repo, JWT-based service auth (user token scope mismatch).
- **Tradeoffs**: Token rotation requires secret management; constant-time compare mitigates timing attacks.
- **Dependencies**: Deployment config, secret injection pipeline.
- **Risks**: Token leakage if injected into repo; must avoid committing secrets.

### Persistence / Restart
- **Decision**: Agent-owned `research_executions` table in existing PostgreSQL DB used by PostgresSaver (not Backend DB/schema). One row per execution: IDs, request digest/body, state, absolute deadline, lease, cancel flag, result/error. `execution_id` PK and unique `(job_id, attempt_id)`; no separate idempotency/cancel table, Redis, or broker.
- **Why**: Use PostgresSaver’s durable checkpoint store; avoid adding Redis/broker; single table for execution state/idempotency.
- **Alternatives discarded**: Separate idempotency table, Redis cache as durable store, message broker queue, external persistence layer.
- **Tradeoffs**: PostgreSQL adds migration ownership to Agent; no separate Redis simplifies ops.
- **Dependencies**: Agent-owned versioned migration; PostgresSaver configuration; lease query logic for claim.
- **Risks**: Lock contention under restart bursts; checkpoint corruption requires `EXECUTION_RECOVERY_FAILED` failure mode.
- **Runtime behavior**: Commit row before 202 same key + same request returns stored resource, mismatch→409. Claim work via PostgreSQL lease (60s lease / 15s heartbeat). On restart, requeue accepted; resume running from same LangGraph checkpoint with same private thread mapping if safe; if unsafe/corrupt/missing, fail as `EXECUTION_RECOVERY_FAILED` and let Backend reconcile; no blind re-execution/new ID. Exactly-once external calls not guaranteed.

### Retention
- **Decision**: Backend automatic retry/reconciliation horizon: 24h. Keep full request/result 7 days after terminal. Compact idempotency tombstone indefinitely.
- **Why**: Allow reconciliation window while bounding storage; preserve audit trail short-term, idempotency long-term.
- **Alternatives discarded**: Unbounded retention, immediate post-terminal deletion, separate archival store for 24h+ data.
- **Tradeoffs**: Storage vs operational flexibility; compact tombstone minimizes long-term footprint.
- **Dependencies**: Retention cleanup scheduled job; checkpoint cleanup coordination.
- **Risks**: GET returns 410 `EXECUTION_RESULT_EXPIRED` after full result expiry; same-ID POST must never create a new execution—Backend must reconcile. Add this to HTTP/error/recovery sections.

### Limits
- **Decision**: Request max 64 KiB UTF-8 (over limit→413 before 202). Result max 2 MiB serialized UTF-8 (over limit→terminal `RESULT_TOO_LARGE`, no truncation). Explicitly unmeasured; validate with real report-size samples. Clarify 10MB upload cap is unrelated.
- **Why**: Reasonable operational bounds; prevent runaway payloads; separate result handling from request limits.
- **Alternatives discarded**: Larger fixed caps without measurement, per-domain variable caps, hard truncation.
- **Tradeoffs**: Hard failure on overflow vs partial results (no truncation). SLO targets need staging validation.
- **Dependencies**: Payload size validation at ingress; result serialization and size check before terminal write.

### Time
- **Decision**: Default deadline 15m, max 30m. Absolute `deadline_at` from original submit. Control-plane client timeouts: connect 3s / pool 2s / read-write 5s. Poll schedule 1,2,4,8,15s cap, ±20% jitter, `Retry-After` cap 30s.
- **Why**: Reasonable defaults for research; bounded exponential backoff with jitter to avoid thundering herd; absolute deadline invariant across retries.
- **Alternatives discarded**: Fixed polling intervals without jitter, server-side poll rate control only, dynamic client-adjusted intervals.
- **Tradeoffs**: Short deadlines faster feedback but may truncate complex research; long polls consume client resources.
- **Dependencies**: Poll scheduler implementation (client); `Retry-After` header support (agent).
- **SLO targets (provisional)**: POST durable 202 p95 ≤2s; GET/DELETE p95 ≤500ms. No completion SLO until measured. Mark all proposed operational values provisional pending staging validation.

### Cancellation / Outcome
- **Decision**: Best-effort cooperative cancellation at node boundaries; 202 `cancellation_requested`, terminal current resource 200, unknown 404. Completion wins terminal race. No hard cancel latency until provider-call timeouts bounded. Preserve existing report rule: 0 evidence→`insufficient_evidence`; 1–4 or errors or missing any of demand/competitors/problems→`completed_with_warnings`; ≥5 with all areas and no errors→`completed`. No automatic Backend retry for a report outcome.
- **Why**: Non-intrusive; respects node boundaries; completion wins race semantics confirmed.
- **Alternatives discarded**: Hard kill mid-execution, synchronous cancel handshake, per-node interrupt API.
- **Tradeoffs**: Cancellation latency bounded by node boundary and provider-call timeouts.
- **Dependencies**: Node-boundary check logic; outcome enum mapping preserved from existing report rule.

### Dependencies Across Domains
- Auth injection/rotation pipeline must be validated before production use.
- Migration and table ownership (Agent-owned `research_executions`) must be verified against PostgresSaver.
- Checkpoint-safe recovery under kill/restart must be verified against `EXECUTION_RECOVERY_FAILED` failure mode.
- Size boundaries and validation gates must be measured with real report-size samples.
- Performance/SLO targets require staging validation before operationalizing defaults.
- Cancellation and outcome semantics require integration tests covering node-boundary cooperation and race conditions.

---

## Implementation Validation Gates

No architecture decision remains pending after owner approval; still verify these gates before implementation. Do not imply these tests have been run.

| Gate | Domain | Verification Required |
|------|--------|----------------------|
| VG1 | Auth | Service bearer token injection/rotation validated; secret outside repo; constant-time compare confirmed |
| VG2 | Persistence | Agent-owned `research_executions` table created via versioned migration; PostgresSaver integration verified; lease claim pattern works under restart |
| VG3 | Recovery | Checkpoint-safe recovery under kill/restart verified; `EXECUTION_RECOVERY_FAILED` failure mode tested; exact-once not guaranteed but documented |
| VG4 | Limits | Request 64 KiB and result 2 MiB size boundaries validated with real report-size samples; unmeasured values confirmed |
| VG5 | Performance/SLO | POST durable 202 p95 ≤2s, GET/DELETE p95 ≤500ms targets validated in staging; provisional operational values confirmed |
| VG6 | Cancellation/Outcome | Best-effort cooperative cancellation at node boundaries tested; completion-wins race semantics confirmed; outcome thresholds verified |

**Note**: Implementation remains unauthorized despite v1.0 design approval. Adding durable execution tracking, idempotency records, and async resource endpoints in Data Agent is a substantial architecture addition requiring separate approval before implementation.

---

## Out-of-Scope / No Implementation Authorization

This document records the approved v1.0 design specification only. Implementation separately unauthorized: no source-code changes, database/schema mutations, tests, or commits were performed in this task.
