// Types and polling for executor job status responses (F3). Mirrors
// research-job.ts adapted to the executor domain: the job status uses
// `executing` instead of `researching`, the artifact carries a generated product
// (`product_jsonb`) rather than a research report, and the decision gate is
// binary (approved/rejected).

export type ExecutorJobStatus =
  | "submitted"
  | "executing"
  | "review_required"
  | "approved"
  | "rejected"
  | "failed"
  | "reconciliation_required"
  | "cancelled";

export type ExecutorArtifactReportStatus =
  | "completed"
  | "completed_with_warnings";

export interface ExecutorArtifactResult {
  artifact_id: string;
  job_id: string;
  attempt_id: string;
  version: number;
  schema_version: string;
  report_status: ExecutorArtifactReportStatus;
  product_jsonb: Record<string, unknown>;
  content_digest: string;
  created_at: string;
}

export interface ExecutorJobAttempt {
  attempt_id: string;
  job_id: string;
  attempt_no: number;
  agent_execution_id: string;
  request_digest: string;
  status: string;
  created_at: string;
  updated_at: string;
  started_at?: string | null;
  ended_at?: string | null;
  error_message?: string | null;
}

export interface ExecutorJobStatusResponse {
  job_id: string;
  conversation_id: string;
  request_json: Record<string, unknown>;
  status: ExecutorJobStatus;
  current_version: number | null;
  created_at: string;
  updated_at: string;
  attempts: ExecutorJobAttempt[];
  result: ExecutorArtifactResult | null;
}

// Result of polling: the status response, plus a marker set when the polling
// attempt limit is reached while the job is still live (not settled).
export type ExecutorJobPollResult = ExecutorJobStatusResponse & {
  pollingEndedWhileRunning?: boolean;
};

// Statuses where the result flow is settled — mirrors the backend terminal states
// for the executor. review_required IS terminal here (the product artifact is
// finalized and awaits the gate-2 decision); reconciliation_required is NOT (the
// backend may recover it to executing/review_required/failed).
export const EXECUTOR_TERMINAL_STATUSES: readonly ExecutorJobStatus[] = [
  "review_required",
  "approved",
  "rejected",
  "failed",
  "cancelled",
];

/** True while the job is still producing its artifact (not settled). */
export function isExecutorLiveStatus(status: ExecutorJobStatus): boolean {
  return !EXECUTOR_TERMINAL_STATUSES.includes(status);
}

// ---------------------------------------------------------------------------
// Executor brief
// ---------------------------------------------------------------------------
// Shape the Agent validates (agent/app/nodes/executor/brief_loader.py): `concept`
// and `mvp_scope` must be objects and `concept.title_stem` must be non-empty.
// The Backend treats the brief as an opaque non-empty JSON object.

export interface ExecutorBrief {
  concept: {
    title_stem: string;
    product_type?: string;
    marketplace?: string;
    niche?: string;
  };
  mvp_scope: {
    format?: string;
    first_version?: string;
  };
  audience?: string;
  differentiation?: string;
}

// Flat form state used by the brief form; converted to the nested brief on submit.
export interface ExecutorBriefForm {
  titleStem: string;
  productType: string;
  marketplace: string;
  niche: string;
  audience: string;
  format: string;
  firstVersion: string;
  differentiation: string;
}

export const EMPTY_EXECUTOR_BRIEF_FORM: ExecutorBriefForm = {
  titleStem: "",
  productType: "",
  marketplace: "",
  niche: "",
  audience: "",
  format: "",
  firstVersion: "",
  differentiation: "",
};

/** Build the nested executor brief from the flat form, omitting empty fields. */
export function buildExecutorBrief(form: ExecutorBriefForm): ExecutorBrief {
  const concept: ExecutorBrief["concept"] = { title_stem: form.titleStem.trim() };
  if (form.productType.trim()) concept.product_type = form.productType.trim();
  if (form.marketplace.trim()) concept.marketplace = form.marketplace.trim();
  if (form.niche.trim()) concept.niche = form.niche.trim();

  const mvp_scope: ExecutorBrief["mvp_scope"] = {};
  if (form.format.trim()) mvp_scope.format = form.format.trim();
  if (form.firstVersion.trim()) mvp_scope.first_version = form.firstVersion.trim();

  const brief: ExecutorBrief = { concept, mvp_scope };
  if (form.audience.trim()) brief.audience = form.audience.trim();
  if (form.differentiation.trim()) brief.differentiation = form.differentiation.trim();
  return brief;
}

/** Human-readable chips summarizing a stored brief (request_json), newest fields first. */
export function executorBriefChips(requestJson: Record<string, unknown>): string[] {
  const concept = (requestJson.concept ?? {}) as Record<string, unknown>;
  const mvp = (requestJson.mvp_scope ?? {}) as Record<string, unknown>;
  const pick = (value: unknown): string | null =>
    typeof value === "string" && value.trim() !== "" ? value.trim() : null;
  return [
    pick(concept.title_stem),
    pick(concept.product_type),
    pick(concept.marketplace),
    pick(concept.niche),
    pick(mvp.format),
    pick(mvp.first_version),
  ].filter((chip): chip is string => chip !== null);
}

// ---------------------------------------------------------------------------
// Polling
// ---------------------------------------------------------------------------

/**
 * Waits `ms` milliseconds, or rejects with "polling aborted" as soon as the signal
 * aborts, clearing the pending timer so no stale wake-up remains.
 */
function sleepWithAbort(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    const onAbort = () => {
      clearTimeout(timer);
      reject(new Error("polling aborted"));
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    if (signal?.aborted) {
      clearTimeout(timer);
      reject(new Error("polling aborted"));
    } else {
      signal?.addEventListener("abort", onAbort, { once: true });
    }
  });
}

/**
 * Polls an executor job's status until it reaches a terminal state or an error occurs.
 *
 * Mirrors pollResearchJobStatus: when the attempt limit is reached the job is by
 * definition still live, so polling does NOT fail — it resolves with the last known
 * status marked `pollingEndedWhileRunning` so the UI keeps showing it as running.
 *
 * @param jobId - The unique identifier for the executor job
 * @param fetchStatus - Fetches the current status; the abort signal is passed through
 * @param options - intervalMs (default 5000), maxAttempts (default 240), signal
 * @throws Error on non-2xx responses or fetch failures, or "polling aborted" on abort
 */
export async function pollExecutorJobStatus(
  jobId: string,
  fetchStatus: (jobId: string, signal?: AbortSignal) => Promise<Response>,
  options?: {
    intervalMs?: number;
    maxAttempts?: number;
    signal?: AbortSignal;
  }
): Promise<ExecutorJobPollResult> {
  const { intervalMs = 5000, maxAttempts = 240, signal } = options ?? {};

  let attemptCount = 0;

  while (true) {
    if (signal?.aborted) {
      throw new Error("polling aborted");
    }

    try {
      // Pass the abort signal so an in-flight status fetch is cancelled on abort.
      const response = await fetchStatus(jobId, signal);

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: Failed to fetch executor job status`);
      }

      const data: ExecutorJobStatusResponse = await response.json();

      if (EXECUTOR_TERMINAL_STATUSES.includes(data.status)) {
        return data;
      }

      attemptCount++;

      // The status just fetched is live (a terminal status returned above), so the
      // job is legitimately still generating: keep the last known status and mark
      // the end of polling instead of surfacing a failure.
      if (attemptCount >= maxAttempts) {
        return { ...data, pollingEndedWhileRunning: true };
      }
    } catch (error) {
      // An abort ends polling quietly; never surface it as a failure.
      if (signal?.aborted) {
        throw new Error("polling aborted", { cause: error });
      }
      if (error instanceof Error) {
        throw error;
      }
      throw new Error(`Failed to fetch executor job status: ${String(error)}`, { cause: error });
    }

    await sleepWithAbort(intervalMs, signal);
  }
}