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
}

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
 * Polls a research job's status until it reaches a terminal state or an error occurs.
 * 
 * @param jobId - The unique identifier for the research job
 * @param fetchStatus - A function to fetch the current status of the job
 * @param options - Configuration options for polling
 * @returns Promise that resolves with the final ResearchJobStatusResponse when terminal status is reached
 * @throws Error on non-2xx HTTP responses, abort signal, or max attempts exceeded
 */
export async function pollResearchJobStatus(
  jobId: string,
  fetchStatus: (jobId: string) => Promise<Response>,
  options?: {
    intervalMs?: number;
    maxAttempts?: number;
    signal?: AbortSignal;
  }
): Promise<ResearchJobStatusResponse> {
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
      const response = await fetchStatus(jobId);
      
      // Throw descriptive error for non-2xx responses
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: Failed to fetch research job status`);
      }

      const data: ResearchJobStatusResponse = await response.json();

      // Check if we've reached a terminal status
      if (TERMINAL_STATUSES.includes(data.status)) {
        return data;
      }

    } catch (error) {
      // If it's already an Error, re-throw it
      if (error instanceof Error) {
        throw error;
      }
      // If not, wrap it
      throw new Error(`Failed to fetch research job status: ${String(error)}`, { cause: error });
    }

    attemptCount++;

    // Check if we've exceeded max attempts
    if (attemptCount >= maxAttempts) {
      throw new Error("polling limit reached");
    }

    // Wait before next poll
    await new Promise(resolve => setTimeout(resolve, intervalMs));
  }
}
