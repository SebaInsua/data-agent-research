import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";
import { applyHermesCandidate, cleanupActiveResources, runHermesTask } from "./runtime.mjs";
import { diffDigest } from "./core.mjs";

const pendingRuns = new Map<string, any>();
const activeResources = new Set<string>();
let runInProgress = false;

function resultText(result: any): string {
  return [
    `Hermes run: ${result.runId}`,
    `Exit code: ${result.exitCode}`,
    `Applied: ${result.applied ? "yes" : "no (review and explicit approval required)"}`,
    `Diff SHA-256: ${result.diffSha256 ?? diffDigest(result.diff ?? "")}`,
    result.applyManifestSha256 ? `Apply manifest SHA-256: ${result.applyManifestSha256}` : "Apply manifest SHA-256: unavailable",
    `Changed files: ${result.changedFiles?.join(", ") || "none"}`,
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
  pi.registerTool({
    name: "hermes_run",
    label: "Hermes Worker",
    description: "Delegate implementation to pinned Hermes v1.0.4 in a disposable, isolated Docker workspace. Supply explicit project-relative includePaths; the original repository is never mounted. Review the complete diff and hash before asking the human for approval. This tool never applies changes.",
    parameters: Type.Object({
      task: Type.String({ description: "Implementation task for Hermes; never include secrets.", minLength: 1, maxLength: 12000 }),
      includePaths: Type.Array(Type.String({ description: "Explicit relative source file to copy into the disposable workspace." }), {
        description: "Files Hermes may read and edit; paths are validated and sensitive/configuration paths are rejected.",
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
      try {
        const result = await runHermesTask({
          cwd: ctx.cwd,
          task: params.task,
          includePaths: params.includePaths,
          signal,
          activeResources,
          pendingRuns,
        });
        const text = resultText(result);
        return {
          content: [{ type: "text", text }],
          details: { ...result, approvalRequired: Boolean(result.diff && result.exitCode === 0 && pendingRuns.has(result.runId)) },
          isError: result.exitCode !== 0 || result.cleanupErrors.length > 0,
        };
      } catch (error) {
        return {
          content: [{ type: "text", text: error instanceof Error ? error.message : String(error) }],
          details: { applied: false },
          isError: true,
        };
      } finally {
        runInProgress = false;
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
      try {
        const result = await applyHermesCandidate({
          candidate,
          runId: params.runId,
          reviewedDiffSha256: params.reviewedDiffSha256,
          reviewedApplyManifestSha256: params.reviewedApplyManifestSha256,
          ctx,
          signal,
        });
        pendingRuns.delete(params.runId);
        return {
          content: [{ type: "text", text: `Applied reviewed Hermes diff ${result.diffSha256}. Files: ${result.changedFiles.join(", ") || "none"}.` }],
          details: { applied: true, ...result },
        };
      } catch (error) {
        pendingRuns.delete(params.runId);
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
