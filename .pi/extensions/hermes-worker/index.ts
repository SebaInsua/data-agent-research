import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { randomUUID } from "node:crypto";
import { Type } from "typebox";
import { applyHermesCandidate, cleanupActiveResources, runHermesTask } from "./runtime.mjs";
import { applyManifestDigest, assertFreshApproval, buildHermesWorkerTask, createHermesAttemptLedger, diffDigest } from "./core.mjs";

const pendingRuns = new Map<string, any>();
const activeResources = new Set<string>();
let runInProgress = false;

function resultText(result: any): string {
  return [
    `Hermes task: ${result.taskId ?? "unknown"}`,
    `Attempt: ${result.attempt ?? "unknown"}`,
    `Hermes run: ${result.runId}`,
    `Exit code: ${result.exitCode}`,
    `Applied: ${result.applied ? "yes" : "no (review and explicit approval required)"}`,
    `Diff SHA-256: ${result.diffSha256 ?? diffDigest(result.diff ?? "")}`,
    result.applyManifestSha256 ? `Apply manifest SHA-256: ${result.applyManifestSha256}` : "Apply manifest SHA-256: unavailable",
    `Changed files: ${result.changedFiles?.join(", ") || "none"}`,
    `Allowed output paths: ${result.allowedOutputPaths?.join(", ") || "none"}`,
    `Cleanup: ${result.cleanupErrors?.length ? result.cleanupErrors.join("; ") : "worker, relay, network, and disposable workspace removed"}`,
    "\n--- stdout ---\n",
    result.stdout || "(empty)",
    "\n--- stderr ---\n",
    result.stderr || "(empty)",
    "\n--- complete diff ---\n",
    result.diff || "(no changes)",
  ].join("\n");
}

export default function (pi: ExtensionAPI) {
  const attemptLedger = createHermesAttemptLedger();

  pi.registerTool({
    name: "hermes_run",
    label: "Hermes Worker",
    description: "Delegate one Luna-planned implementation task to pinned Hermes v1.0.4 in a disposable Docker workspace. Each task needs a stable taskId, objective, hypothesis, and scope. After each run, call hermes_review_result with Luna's independent verdict. A second attempt requires correction_required, the exact first run ID, Luna's concrete diagnosis, and correction. After two attempts, equivalent retries are blocked; only a linked task with a new hypothesis and revised scope can start another cycle. Apply remains a separate human-approved action.",
    parameters: Type.Object({
      taskId: Type.String({ description: "Unique stable identifier for this implementation task.", minLength: 1, maxLength: 128, pattern: "^[A-Za-z0-9][A-Za-z0-9._:-]*$" }),
      attempt: Type.Union([Type.Literal(1), Type.Literal(2)], { description: "First attempt or the single Luna-guided correction attempt." }),
      objective: Type.String({ description: "The bounded outcome Luna planned.", minLength: 1, maxLength: 4000 }),
      hypothesis: Type.String({ description: "Luna's current technical hypothesis for the task.", minLength: 1, maxLength: 4000 }),
      scope: Type.String({ description: "The concrete authorized scope; revise it for a successor task.", minLength: 1, maxLength: 4000 }),
      task: Type.String({ description: "Precise implementation instructions for Hermes; never include secrets.", minLength: 1, maxLength: 12000 }),
      previousRunId: Type.Optional(Type.String({ description: "Exact first-attempt run ID required for attempt two.", minLength: 1, maxLength: 128 })),
      lunaDiagnosis: Type.Optional(Type.String({ description: "Luna's diagnosis of the first attempt, required for attempt two.", minLength: 1, maxLength: 4000 })),
      correction: Type.Optional(Type.String({ description: "Luna's concrete corrective instructions, required for attempt two.", minLength: 1, maxLength: 4000 })),
      supersedesTaskId: Type.Optional(Type.String({ description: "Blocked task ID whose failure is being addressed by a new hypothesis and revised scope." })),
      rootCauseAnalysis: Type.Optional(Type.String({ description: "Luna's root-cause analysis, required for a successor to a blocked task.", minLength: 1, maxLength: 4000 })),
      allowedOutputPaths: Type.Array(Type.String({ description: "Explicit relative path Hermes may create, modify, or delete." }), {
        description: "Independent output allowlist; every changed path must match one of these entries exactly.",
        minItems: 1,
        maxItems: 128,
        uniqueItems: true,
      }),
      includePaths: Type.Array(Type.String({ description: "Explicit relative source file to copy into the disposable workspace." }), {
        description: "Files copied into the workspace; this is separate from the output write allowlist. Sensitive/configuration paths are rejected.",
        minItems: 1,
        maxItems: 128,
        uniqueItems: true,
      }),
    }),
    async execute(_toolCallId, params, signal, _onUpdate, ctx) {
      if (runInProgress) {
        return { content: [{ type: "text", text: "A Hermes Worker run is already active; wait for it to finish." }], details: {}, isError: true };
      }
      runInProgress = true;
      const runId = randomUUID();
      let attemptStarted = false;
      let attemptFinished = false;
      try {
        attemptLedger.beginAttempt(params);
        attemptStarted = true;
        const result = await runHermesTask({
          cwd: ctx.cwd,
          task: buildHermesWorkerTask(params),
          taskId: params.taskId,
          runId,
          includePaths: params.includePaths,
          allowedOutputPaths: params.allowedOutputPaths,
          signal,
          activeResources,
          pendingRuns,
        });
        attemptLedger.finishAttempt({ taskId: params.taskId, runId: result.runId, exitCode: result.exitCode });
        attemptFinished = true;
        result.attempt = params.attempt;
        const text = resultText(result);
        return {
          content: [{ type: "text", text }],
          details: { ...result, taskId: params.taskId, attempt: params.attempt, approvalRequired: Boolean(result.diff && result.exitCode === 0 && pendingRuns.has(result.runId)) },
          isError: result.exitCode !== 0 || result.cleanupErrors.length > 0,
        };
      } catch (error) {
        if (attemptStarted && !attemptFinished) {
          try { attemptLedger.finishAttempt({ taskId: params.taskId, runId, exitCode: 125 }); } catch {}
        }
        return {
          content: [{ type: "text", text: error instanceof Error ? error.message : String(error) }],
          details: { applied: false, taskId: params.taskId, attempt: params.attempt, runId },
          isError: true,
        };
      } finally {
        runInProgress = false;
      }
    },
  });

  pi.registerTool({
    name: "hermes_review_result",
    label: "Record Luna's Hermes review",
    description: "Record Luna's independent verdict for an exact completed Hermes run. Choose accepted only after reviewing its result. Choose correction_required with a concrete diagnosis and correction to authorize the one second attempt. Accepted diffs still require hermes_apply and interactive human confirmation.",
    parameters: Type.Object({
      taskId: Type.String({ description: "Task identifier returned by hermes_run." }),
      runId: Type.String({ description: "Exact completed run ID returned by hermes_run." }),
      verdict: Type.Union([Type.Literal("accepted"), Type.Literal("correction_required")]),
      reviewedDiffSha256: Type.Optional(Type.String({ description: "Exact diff hash from the run result; required when a candidate diff exists.", pattern: "^[0-9a-f]{64}$" })),
      reviewedApplyManifestSha256: Type.Optional(Type.String({ description: "Exact apply manifest hash; required when a candidate diff exists.", pattern: "^[0-9a-f]{64}$" })),
      lunaDiagnosis: Type.Optional(Type.String({ description: "Concrete Luna diagnosis; required for correction_required.", minLength: 1, maxLength: 4000 })),
      correction: Type.Optional(Type.String({ description: "Concrete Luna correction; required for correction_required.", minLength: 1, maxLength: 4000 })),
    }),
    async execute(_toolCallId, params) {
      const record = attemptLedger.getTask(params.taskId);
      if (!record || record.status !== "awaiting-review" || record.lastRunId !== params.runId) {
        return { content: [{ type: "text", text: "Luna review must refer to the exact completed Hermes run awaiting review." }], details: {}, isError: true };
      }
      const candidate = pendingRuns.get(params.runId);
      if (candidate) {
        try {
          if (candidate.taskId !== params.taskId) throw new Error("Hermes candidate task ID does not match the requested review.");
          assertFreshApproval(candidate, params.runId, params.reviewedDiffSha256);
          if (applyManifestDigest(candidate) !== candidate.applyManifestSha256 || params.reviewedApplyManifestSha256 !== candidate.applyManifestSha256) {
            throw new Error("Reviewed apply manifest does not match the exact Hermes candidate.");
          }
        } catch (error) {
          return { content: [{ type: "text", text: error instanceof Error ? error.message : String(error) }], details: {}, isError: true };
        }
      }
      try {
        const reviewed = attemptLedger.recordReview(params);
        if (params.verdict === "correction_required") pendingRuns.delete(params.runId);
        const next = reviewed.status === "accepted"
          ? "Luna accepted this result; applying it still requires hermes_apply and interactive human confirmation."
          : reviewed.status === "retry-ready"
            ? "Luna recorded the diagnosis and correction; exactly one second attempt is now allowed."
            : "The task is blocked after two attempts; a successor requires Luna root-cause analysis, a different hypothesis, and revised scope.";
        return { content: [{ type: "text", text: next }], details: reviewed };
      } catch (error) {
        return { content: [{ type: "text", text: error instanceof Error ? error.message : String(error) }], details: {}, isError: true };
      }
    },
  });

  pi.registerTool({
    name: "hermes_apply",
    label: "Apply reviewed Hermes diff",
    description: "Apply one exact hermes_run candidate only after Luna has reviewed its complete diff and the human has explicitly approved. Pass the runId, exact diff SHA-256, and apply manifest SHA-256 from the result. The tool rejects changed diffs, paths, file hashes, stale base files, and non-interactive sessions, then asks for an interactive confirmation displaying both hashes. Never use before human approval.",
    parameters: Type.Object({
      runId: Type.String({ description: "Run ID returned by hermes_run." }),
      reviewedDiffSha256: Type.String({ description: "Exact SHA-256 diff hash returned by hermes_run; mismatch invalidates approval.", pattern: "^[0-9a-f]{64}$" }),
      reviewedApplyManifestSha256: Type.String({ description: "Exact SHA-256 apply manifest binding changed paths and before/after file hashes; mismatch invalidates approval.", pattern: "^[0-9a-f]{64}$" }),
    }),
    async execute(_toolCallId, params, signal, _onUpdate, ctx) {
      const candidate = pendingRuns.get(params.runId);
      let applyStarted = false;
      try {
        if (!candidate?.taskId) throw new Error("Unknown or unreviewed Hermes candidate.");
        attemptLedger.assertCanApply({ taskId: candidate.taskId, runId: params.runId });
        applyStarted = true;
        const result = await applyHermesCandidate({
          candidate,
          runId: params.runId,
          reviewedDiffSha256: params.reviewedDiffSha256,
          reviewedApplyManifestSha256: params.reviewedApplyManifestSha256,
          ctx,
          signal,
        });
        if (candidate?.taskId) attemptLedger.markApplied({ taskId: candidate.taskId, runId: params.runId });
        pendingRuns.delete(params.runId);
        return {
          content: [{ type: "text", text: `Applied reviewed Hermes diff ${result.diffSha256}. Files: ${result.changedFiles.join(", ") || "none"}.` }],
          details: { applied: true, ...result },
        };
      } catch (error) {
        if (applyStarted) pendingRuns.delete(params.runId);
        return {
          content: [{ type: "text", text: error instanceof Error ? error.message : String(error) }],
          details: { applied: false, runId: params.runId },
          isError: true,
        };
      }
    },
  });

  pi.on("session_shutdown", async () => {
    const errors = await cleanupActiveResources(activeResources);
    if (errors.length) console.error(`[Hermes Worker] Shutdown cleanup errors: ${errors.join("; ")}`);
    pendingRuns.clear();
  });
}
