// Types for research job status responses
export type ResearchJobStatus = 
  | "submitted"
  | "researching"
  | "needs_clarification"
  | "review_required"
  | "approved"
  | "rejected"
  | "failed"
  | "reconciliation_required"
  | "cancelled";

export type ResearchArtifactReportStatus = 
  | "completed"
  | "completed_with_warnings"
  | "insufficient_evidence";

export interface ResearchArtifactResult {
  artifact_id: string;
  job_id: string;
  attempt_id: string;
  version: number;
  schema_version: string;
  report_status: ResearchArtifactReportStatus;
  report_jsonb: Record<string, unknown>;
  content_digest: string;
  created_at: string;
}

// Live progress the Agent reports for the current research execution (F6).
// `current_node` is the research-graph node the job is on; it is null until the
// Agent starts the execution or the Agent progress migration (006) is not applied.
export interface ResearchJobProgress {
  current_node: string | null;
  node_updated_at: string | null;
}

export interface ResearchJobStatusResponse {
  job_id: string;
  conversation_id: string;
  request_json: Record<string, unknown>;
  status: ResearchJobStatus;
  current_version: number | null;
  created_at: string;
  updated_at: string;
  attempts: Array<{
    attempt_id: string;
    status: string;
    started_at: string;
    completed_at?: string;
    error_message?: string;
  }>;
  result: ResearchArtifactResult | null;
  // Passthrough of the Agent's live progress. Present on every status response;
  // null when the Agent does not report it (older Agent or migration not applied).
  progress?: ResearchJobProgress | null;
}

// Result of polling: the status response, plus a marker set when the polling
// attempt limit is reached while the job is still live (not settled).
export type ResearchJobPollResult = ResearchJobStatusResponse & {
  pollingEndedWhileRunning?: boolean;
};

// Statuses where the result flow is settled — mirrors backend _JOB_TERMINAL_STATUSES.
// Polling stops when any of these is reached. Note: review_required IS terminal here
// (the result artifact is finalized and awaits review); reconciliation_required is NOT
// (the backend may recover it to researching/review_required/failed).
export const TERMINAL_STATUSES: readonly ResearchJobStatus[] = [
  "review_required",
  "approved",
  "rejected",
  "failed",
  "cancelled",
];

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
 * Polls a research job's status until it reaches a terminal state or an error occurs.
 * 
 * When the attempt limit is reached the job is by definition still live (a terminal
 * status would have been returned earlier), so polling does NOT fail: it resolves
 * with the last known status response marked with `pollingEndedWhileRunning`, so the
 * UI can keep showing the job as running.
 * 
 * @param jobId - The unique identifier for the research job
 * @param fetchStatus - A function to fetch the current status of the job; the abort signal is passed through so an in-flight fetch is cancelled on abort
 * @param options - Configuration options for polling
 * @returns Promise that resolves with the ResearchJobStatusResponse when a terminal status is reached, or with the live response marked `pollingEndedWhileRunning` when the attempt limit is reached
 * @throws Error on non-2xx HTTP responses or fetch failures, or "polling aborted" on abort
 */
export async function pollResearchJobStatus(
  jobId: string,
  fetchStatus: (jobId: string, signal?: AbortSignal) => Promise<Response>,
  options?: {
    intervalMs?: number;
    maxAttempts?: number;
    signal?: AbortSignal;
  }
): Promise<ResearchJobPollResult> {
  const {
    intervalMs = 5000,
    maxAttempts = 240,
    signal,
  } = options ?? {};

  let attemptCount = 0;

  while (true) {
    // Check if polling was aborted
    if (signal?.aborted) {
      throw new Error("polling aborted");
    }

    try {
      // Pass the abort signal so an in-flight status fetch is cancelled on abort.
      const response = await fetchStatus(jobId, signal);
      
      // Throw descriptive error for non-2xx responses
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: Failed to fetch research job status`);
      }

      const data: ResearchJobStatusResponse = await response.json();

      // Check if we've reached a terminal status
      if (TERMINAL_STATUSES.includes(data.status)) {
        return data;
      }

      attemptCount++;

      // Check if we've exceeded max attempts. The status just fetched is live
      // (a terminal status returned above), so the job is legitimately still
      // researching: keep the last known status and mark the end of polling
      // instead of surfacing a failure.
      if (attemptCount >= maxAttempts) {
        return { ...data, pollingEndedWhileRunning: true };
      }

    } catch (error) {
      // An abort (loop top, in-flight fetch, or a fetch rejection caused by it)
      // ends polling quietly; never surface it as a failure.
      if (signal?.aborted) {
        throw new Error("polling aborted", { cause: error });
      }
      // If it's already an Error, re-throw it
      if (error instanceof Error) {
        throw error;
      }
      // If not, wrap it
      throw new Error(`Failed to fetch research job status: ${String(error)}`, { cause: error });
    }

    // Wait before next poll, clearing the timer and waking up immediately on abort
    await sleepWithAbort(intervalMs, signal);
  }
}
