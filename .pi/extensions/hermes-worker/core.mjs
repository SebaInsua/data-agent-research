import crypto from "node:crypto";
import path from "node:path";

const DENIED_SEGMENTS = new Set([
  ".git", ".pi", ".qwen", ".ssh", ".aws", ".azure", ".gcloud", ".kube", ".gnupg", ".docker", ".config",
  "node_modules", "vendor", "secrets", "credentials",
]);
const DENIED_NAMES = /^(?:\.env(?:\..*)?|.*\.env(?:\..*)?|\.envrc(?:\..*)?|.*\.envrc(?:\..*)?|\.bashrc|\.bash_profile|\.profile|\.zshrc|\.zprofile|\.zshenv|\.gitconfig|\.git-credentials|\.gitcookies|local\.settings\.json|\.npmrc|\.pypirc|\.netrc|id_rsa|id_ed25519|service[-_]account(?:\..*)?|.*\.(?:pem|key|p12|pfx))$/i;
const DENIED_SECRET_COMPONENT = /(?:^|[._-])(?:secrets?|tokens?|credentials?|passwords?|private[-_]?keys?)(?:[._-]|$)/i;

export function validateRelativePath(value) {
  if (typeof value !== "string" || value.length === 0 || value.includes("\0")) {
    throw new Error("Workspace paths must be non-empty relative file paths.");
  }
  const normalized = value.replaceAll("\\", "/");
  if (normalized.startsWith("/") || /^[a-zA-Z]:/.test(normalized) || normalized.startsWith("//")) {
    throw new Error(`Absolute workspace path is not allowed: ${value}`);
  }
  const segments = normalized.split("/");
  if (segments.some((part) => !part || part === "." || part === "..")) {
    throw new Error(`Workspace path traversal is not allowed: ${value}`);
  }
  if (segments.some((part) => DENIED_SEGMENTS.has(part.toLowerCase()) || DENIED_NAMES.test(part) || DENIED_SECRET_COMPONENT.test(part))) {
    throw new Error(`Sensitive or runtime configuration path is not allowed: ${value}`);
  }
  return segments.join("/");
}

export function diffDigest(diff) {
  return crypto.createHash("sha256").update(diff, "utf8").digest("hex");
}

export function contentDigest(content) {
  return crypto.createHash("sha256").update(content).digest("hex");
}

export function validateAllowedOutputPaths(changedFiles, allowedOutputPaths) {
  if (!Array.isArray(changedFiles)) throw new Error("Hermes changedFiles must be an array.");
  if (!Array.isArray(allowedOutputPaths) || allowedOutputPaths.length < 1 || allowedOutputPaths.length > 128) {
    throw new Error("allowedOutputPaths must contain 1-128 explicit relative paths.");
  }
  const keyOf = (relative) => process.platform === "win32" ? relative.toLocaleLowerCase("en-US") : relative;
  const allowed = new Set();
  for (const raw of allowedOutputPaths) {
    const relative = validateRelativePath(raw);
    const key = keyOf(relative);
    if (allowed.has(key)) throw new Error(`Duplicate allowed output path: ${relative}`);
    allowed.add(key);
  }
  const seenChanges = new Set();
  for (const raw of changedFiles) {
    const relative = validateRelativePath(raw);
    if (relative !== raw) throw new Error(`Changed output path is not canonical: ${raw}`);
    const key = keyOf(relative);
    if (seenChanges.has(key)) throw new Error(`Duplicate Hermes changed path: ${relative}`);
    seenChanges.add(key);
    if (!allowed.has(key)) throw new Error(`Hermes output path is outside the explicitly allowed scope: ${relative}`);
  }
  return true;
}

export function applyManifestDigest(candidate) {
  if (!candidate || typeof candidate.diff !== "string" || diffDigest(candidate.diff) !== candidate.diffSha256) {
    throw new Error("Hermes diff is invalid; apply manifest cannot be created.");
  }
  if (!Array.isArray(candidate.changedFiles) || !(candidate.baseFiles instanceof Map) || !(candidate.afterFiles instanceof Map)) {
    throw new Error("Hermes apply manifest inputs are invalid.");
  }
  validateAllowedOutputPaths(candidate.changedFiles, candidate.allowedOutputPaths);
  const allowedOutputPaths = candidate.allowedOutputPaths.map(validateRelativePath).sort();
  const paths = [...candidate.changedFiles];
  if (new Set(paths).size !== paths.length) throw new Error("Hermes apply manifest contains duplicate paths.");
  const files = paths.sort().map((file) => {
    if (validateRelativePath(file) !== file) throw new Error(`Invalid Hermes apply path: ${file}`);
    const baseSha256 = candidate.baseFiles.has(file) ? candidate.baseFiles.get(file) : null;
    if (baseSha256 !== null && !/^[0-9a-f]{64}$/.test(baseSha256)) throw new Error(`Invalid base hash for ${file}.`);
    let afterSha256 = null;
    if (candidate.afterFiles.has(file)) {
      const after = candidate.afterFiles.get(file);
      if (!Buffer.isBuffer(after) && !(after instanceof Uint8Array)) throw new Error(`Invalid candidate bytes for ${file}.`);
      afterSha256 = contentDigest(after);
    }
    if (baseSha256 === null && afterSha256 === null) throw new Error(`Apply manifest path has no approved content: ${file}.`);
    if (baseSha256 !== null && afterSha256 !== null && baseSha256 === afterSha256) throw new Error(`Apply manifest path is unchanged: ${file}.`);
    return { path: file, baseSha256, afterSha256 };
  });
  return contentDigest(JSON.stringify({ diffSha256: candidate.diffSha256, allowedOutputPaths, files }));
}

export function assertFreshApproval(candidate, runId, reviewedDiffSha256) {
  if (!candidate || candidate.runId !== runId) {
    throw new Error("Unknown or stale Hermes run; approval is invalid.");
  }
  const current = diffDigest(candidate.diff);
  if (current !== candidate.diffSha256 || reviewedDiffSha256 !== current) {
    throw new Error("Hermes diff changed after review; approval is invalidated.");
  }
  return true;
}

export function isInside(root, candidate) {
  const relative = path.relative(root, candidate);
  return relative === "" || (!relative.startsWith(`..${path.sep}`) && relative !== ".." && !path.isAbsolute(relative));
}

export function toDockerPath(value) {
  return path.resolve(value).replaceAll("\\", "/");
}

export function buildHermesWorkerTask(params) {
  if (!params || typeof params !== "object") throw new Error("Hermes worker task packet is required.");
  const taskId = requiredLedgerText(params.taskId, "taskId", 128);
  const objective = requiredLedgerText(params.objective, "objective");
  const hypothesis = requiredLedgerText(params.hypothesis, "hypothesis");
  const scope = requiredLedgerText(params.scope, "scope");
  const task = requiredLedgerText(params.task, "task", 12000);
  if (params.attempt !== 1 && params.attempt !== 2) throw new Error("Hermes task attempt must be 1 or 2.");
  const attemptContext = params.attempt === 2
    ? [`Luna diagnosis of the prior attempt: ${requiredLedgerText(params.lunaDiagnosis, "lunaDiagnosis")}`, `Concrete correction from Luna: ${requiredLedgerText(params.correction, "correction")}`]
    : [];
  const successorContext = params.supersedesTaskId
    ? [`Supersedes blocked task: ${requiredLedgerText(params.supersedesTaskId, "supersedesTaskId", 128)}`, `Luna root-cause analysis: ${requiredLedgerText(params.rootCauseAnalysis, "rootCauseAnalysis")}`]
    : [];
  const allowedOutputPaths = Array.isArray(params.allowedOutputPaths) ? params.allowedOutputPaths : [];
  return [
    "You are the technical executor only. Do not make architecture decisions, expand scope, or perform unrelated refactors.",
    "Use only the task and scope below. If a dependency, ambiguity, or decision exceeds this assignment, stop and report the blocker instead of guessing.",
    "Run the task-specific tests available in the supplied workspace and report changed files, exact test results, errors, and blockers.",
    `Task ID: ${taskId}`,
    `Attempt: ${params.attempt}`,
    `Objective: ${objective}`,
    `Hypothesis: ${hypothesis}`,
    `Authorized scope: ${scope}`,
    `Allowed output paths: ${allowedOutputPaths.join(", ")}`,
    ...successorContext,
    ...attemptContext,
    "Assigned implementation task:",
    task,
  ].join("\n\n");
}

function requiredLedgerText(value, name, maxLength = 4000) {
  if (typeof value !== "string" || !value.trim() || value.length > maxLength) {
    throw new Error(`${name} must be a non-empty string of at most ${maxLength} characters.`);
  }
  return value.trim().replace(/\s+/g, " ");
}

function canonicalLedgerText(value) {
  return value.trim().replace(/\s+/g, " ").toLocaleLowerCase("en-US");
}

export function createHermesAttemptLedger() {
  const tasks = new Map();

  function beginAttempt(input) {
    if (!input || typeof input !== "object") throw new Error("Hermes task attempt input is required.");
    const taskId = requiredLedgerText(input.taskId, "taskId", 128);
    if (!/^[A-Za-z0-9][A-Za-z0-9._:-]*$/.test(taskId)) throw new Error("taskId contains unsupported characters.");
    if (input.attempt !== 1 && input.attempt !== 2) throw new Error("Hermes task attempt must be 1 or 2.");
    const objective = requiredLedgerText(input.objective, "objective");
    const hypothesis = requiredLedgerText(input.hypothesis, "hypothesis");
    const scope = requiredLedgerText(input.scope, "scope");

    if (input.attempt === 1) {
      if (tasks.has(taskId)) throw new Error(`Task ${taskId} is already registered or blocked; equivalent repetition is not allowed.`);
      let supersedes;
      if (input.supersedesTaskId !== undefined) {
        const supersedesTaskId = requiredLedgerText(input.supersedesTaskId, "supersedesTaskId", 128);
        supersedes = tasks.get(supersedesTaskId);
        if (!supersedes || supersedes.attempts !== 2 || supersedes.status !== "blocked") {
          throw new Error("A revised task may supersede only a task blocked after its second attempt.");
        }
        const rootCauseAnalysis = requiredLedgerText(input.rootCauseAnalysis, "rootCauseAnalysis");
        if (canonicalLedgerText(objective) !== canonicalLedgerText(supersedes.objective)) {
          throw new Error("A superseding task must retain the blocked task objective.");
        }
        if (canonicalLedgerText(hypothesis) === canonicalLedgerText(supersedes.hypothesis) || canonicalLedgerText(scope) === canonicalLedgerText(supersedes.scope)) {
          throw new Error("A superseding task requires both a different hypothesis and a revised scope.");
        }
        if (rootCauseAnalysis.length < 20) throw new Error("rootCauseAnalysis must explain the diagnosed cause before a new cycle.");
      } else {
        const equivalent = [...tasks.values()].find((record) => record.attempts === 2 && record.status === "blocked" &&
          canonicalLedgerText(record.objective) === canonicalLedgerText(objective));
        if (equivalent) throw new Error(`Equivalent task is blocked; declare a revised task that supersedes ${equivalent.taskId}.`);
      }
      tasks.set(taskId, { taskId, objective, hypothesis, scope, attempts: 1, status: "running", supersedesTaskId: supersedes?.taskId });
      return { taskId, attempt: 1 };
    }

    const record = tasks.get(taskId);
    if (!record || record.attempts !== 1 || record.status !== "retry-ready") {
      throw new Error("Attempt two is unavailable until Luna reviews the first attempt and records correction_required.");
    }
    const previousRunId = requiredLedgerText(input.previousRunId, "previousRunId", 128);
    if (previousRunId !== record.lastRunId) throw new Error("Attempt two must reference the exact first-attempt run.");
    if (typeof input.lunaDiagnosis !== "string" || !input.lunaDiagnosis.trim() || typeof input.correction !== "string" || !input.correction.trim()) {
      throw new Error("Attempt two requires a Luna diagnosis and a concrete correction.");
    }
    const lunaDiagnosis = requiredLedgerText(input.lunaDiagnosis, "lunaDiagnosis");
    const correction = requiredLedgerText(input.correction, "correction");
    if (canonicalLedgerText(objective) !== canonicalLedgerText(record.objective) ||
        canonicalLedgerText(hypothesis) !== canonicalLedgerText(record.hypothesis) ||
        canonicalLedgerText(scope) !== canonicalLedgerText(record.scope)) {
      throw new Error("Attempt two must remain within the original task hypothesis and scope.");
    }
    if (lunaDiagnosis.length < 20 || correction.length < 20) {
      throw new Error("Attempt two requires a concrete Luna diagnosis and correction (at least 20 characters each).");
    }
    if (lunaDiagnosis !== record.lunaDiagnosis || correction !== record.correction) {
      throw new Error("Attempt two must use the exact diagnosis and correction recorded by Luna.");
    }
    record.attempts = 2;
    record.status = "running";
    record.lunaDiagnosis = lunaDiagnosis;
    record.correction = correction;
    return { taskId, attempt: 2, lunaDiagnosis, correction };
  }

  function finishAttempt({ taskId, runId, exitCode }) {
    const record = tasks.get(taskId);
    if (!record || record.status !== "running") throw new Error(`No active Hermes attempt exists for task ${taskId}.`);
    const completedRunId = requiredLedgerText(runId, "runId", 128);
    if (!Number.isInteger(exitCode)) throw new Error("Hermes attempt exitCode must be an integer.");
    record.lastRunId = completedRunId;
    record.lastExitCode = exitCode;
    record.status = "awaiting-review";
    return { taskId, attempts: record.attempts, status: record.status };
  }

  function recordReview({ taskId, runId, verdict, lunaDiagnosis, correction }) {
    const record = tasks.get(taskId);
    if (!record || record.status !== "awaiting-review" || record.lastRunId !== runId) {
      throw new Error("Luna review must reference the exact completed Hermes run awaiting review.");
    }
    if (verdict === "accepted") {
      if (record.lastExitCode !== 0) throw new Error("A failed Hermes run cannot be accepted; record correction_required instead.");
      record.status = "accepted";
      return { taskId, runId, attempts: record.attempts, status: record.status };
    }
    if (verdict !== "correction_required") throw new Error("Luna review verdict must be accepted or correction_required.");
    const diagnosis = requiredLedgerText(lunaDiagnosis, "lunaDiagnosis");
    const correctiveAction = requiredLedgerText(correction, "correction");
    if (diagnosis.length < 20 || correctiveAction.length < 20) throw new Error("Luna diagnosis and correction must be concrete (at least 20 characters each).");
    record.lunaDiagnosis = diagnosis;
    record.correction = correctiveAction;
    record.status = record.attempts === 1 ? "retry-ready" : "blocked";
    return { taskId, runId, attempts: record.attempts, status: record.status };
  }

  function assertCanApply({ taskId, runId }) {
    const record = tasks.get(taskId);
    if (!record || record.status !== "accepted" || record.lastRunId !== runId) {
      throw new Error("Luna must accept this exact Hermes result before human-approved apply.");
    }
    return true;
  }

  function markApplied({ taskId, runId }) {
    assertCanApply({ taskId, runId });
    tasks.get(taskId).status = "applied";
    return true;
  }

  function getTask(taskId) {
    const record = tasks.get(taskId);
    return record ? { ...record } : undefined;
  }

  return { beginAttempt, finishAttempt, recordReview, assertCanApply, markApplied, getTask };
}
