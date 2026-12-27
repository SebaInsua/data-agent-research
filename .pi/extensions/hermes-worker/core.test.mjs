import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { assertFreshApproval, contentDigest, diffDigest, validateRelativePath } from "./core.mjs";
import { cleanupActiveResources } from "./runtime.mjs";

function testApplyManifestDigest(candidate) {
  const files = [...candidate.changedFiles].sort().map((file) => ({
    path: file,
    baseSha256: candidate.baseFiles.get(file) ?? null,
    afterSha256: candidate.afterFiles.has(file) ? contentDigest(candidate.afterFiles.get(file)) : null,
  }));
  return contentDigest(JSON.stringify({ diffSha256: candidate.diffSha256, allowedOutputPaths: [...candidate.allowedOutputPaths].sort(), files }));
}

test("apply rejects candidate paths or bytes changed after the reviewed manifest", async () => {
  const { applyHermesCandidate } = await import("./runtime.mjs");
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "hermes-apply-manifest-test-"));
  const allowed = path.join(root, "allowed.txt");
  const before = Buffer.from("before\\n");
  const approvedAfter = Buffer.from("approved\\n");
  const diff = "diff --git a/allowed.txt b/allowed.txt\\n--- a/allowed.txt\\n+++ b/allowed.txt\\n";
  const makeCandidate = (runId) => {
    const candidate = {
      runId,
      projectRoot: root,
      diff,
      diffSha256: diffDigest(diff),
      changedFiles: ["allowed.txt"],
      allowedOutputPaths: ["allowed.txt"],
      baseFiles: new Map([["allowed.txt", contentDigest(before)]]),
      afterFiles: new Map([["allowed.txt", approvedAfter]]),
    };
    candidate.applyManifestSha256 = testApplyManifestDigest(candidate);
    return candidate;
  };
  const apply = (candidate, confirm) => applyHermesCandidate({
    candidate,
    runId: candidate.runId,
    reviewedDiffSha256: candidate.diffSha256,
    reviewedApplyManifestSha256: candidate.applyManifestSha256,
    ctx: { hasUI: true, ui: { confirm } },
  });
  try {
    await fs.writeFile(allowed, before);
    let confirmationText = "";
    const injectedPath = makeCandidate("manifest-path");
    await assert.rejects(
      apply(injectedPath, async (_title, description) => {
        confirmationText = description;
        injectedPath.changedFiles.push("outside.txt");
        injectedPath.afterFiles.set("outside.txt", Buffer.from("not reviewed\\n"));
        return true;
      }),
      /outside.*allowed|apply manifest.*changed|approval.*invalid/i,
    );
    assert.match(confirmationText, new RegExp(injectedPath.applyManifestSha256));
    assert.equal(await fs.readFile(allowed, "utf8"), before.toString());
    await assert.rejects(fs.lstat(path.join(root, "outside.txt")), { code: "ENOENT" });

    const injectedBytes = makeCandidate("manifest-bytes");
    await assert.rejects(
      apply(injectedBytes, async () => {
        injectedBytes.afterFiles.set("allowed.txt", Buffer.from("tampered\\n"));
        return true;
      }),
      /apply manifest.*changed|approval.*invalid/i,
    );
    assert.equal(await fs.readFile(allowed, "utf8"), before.toString());
  } finally {
    await fs.rm(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 50 });
  }
});

test("apply preserves an edit made while the confirmation prompt is open", async () => {
  const { applyHermesCandidate } = await import("./runtime.mjs");
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "hermes-confirm-race-test-"));
  const target = path.join(root, "approved.txt");
  const before = Buffer.from("before\\n");
  const after = Buffer.from("approved\\n");
  const diff = "diff --git a/approved.txt b/approved.txt\\n";
  const candidate = {
    runId: "confirm-race",
    projectRoot: root,
    diff,
    diffSha256: diffDigest(diff),
    changedFiles: ["approved.txt"],
    allowedOutputPaths: ["approved.txt"],
    baseFiles: new Map([["approved.txt", contentDigest(before)]]),
    afterFiles: new Map([["approved.txt", after]]),
  };
  candidate.applyManifestSha256 = testApplyManifestDigest(candidate);
  try {
    await fs.writeFile(target, before);
    await assert.rejects(
      applyHermesCandidate({
        candidate,
        runId: candidate.runId,
        reviewedDiffSha256: candidate.diffSha256,
        reviewedApplyManifestSha256: candidate.applyManifestSha256,
        ctx: {
          hasUI: true,
          ui: { confirm: async () => { await fs.writeFile(target, "concurrent during confirmation\\n"); return true; } },
        },
      }),
      /Base file changed after review/i,
    );
    assert.equal(await fs.readFile(target, "utf8"), "concurrent during confirmation\\n");
    assert.equal((await fs.readdir(root)).some((name) => name.startsWith(".hermes-backups-confirm-race-")), false);
  } finally {
    await fs.rm(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 50 });
  }
});

test("snapshot Git commits cannot execute hooks or inherit user-global config", async () => {
  const { createSnapshotGitEnvironment } = await import("./runtime.mjs");
  assert.equal(typeof createSnapshotGitEnvironment, "function");

  const root = await fs.mkdtemp(path.join(os.tmpdir(), "hermes-git-config-test-"));
  const workspace = path.join(root, "workspace");
  const gitDir = path.join(root, "snapshot.git");
  const hostHooks = path.join(root, "host-hooks");
  const hostGlobalConfig = path.join(root, "host.gitconfig");
  const marker = path.join(root, "hook-ran.txt");
  try {
    await fs.mkdir(workspace, { recursive: true });
    await fs.mkdir(hostHooks, { recursive: true });
    await fs.writeFile(path.join(workspace, "source.txt"), "source\n");
    await fs.writeFile(hostGlobalConfig, `[core]\n\thooksPath = ${hostHooks.replaceAll("\\", "/")}\n`);
    const hookScript = `#!/bin/sh\nprintf ran > "${marker.replaceAll("\\", "/")}"\n`;
    await fs.writeFile(path.join(hostHooks, "pre-commit"), hookScript, { mode: 0o755 });

    const hostEnv = {
      ...process.env,
      GIT_CONFIG_GLOBAL: hostGlobalConfig,
      GIT_CONFIG_NOSYSTEM: "0",
      GIT_CONFIG_COUNT: "1",
      GIT_CONFIG_KEY_0: "core.hooksPath",
      GIT_CONFIG_VALUE_0: hostHooks,
      GIT_CONFIG_PARAMETERS: "'core.hooksPath=host-hooks'",
      GIT_TEMPLATE_DIR: hostHooks,
    };
    const env = createSnapshotGitEnvironment(gitDir, workspace, hostEnv);
    const initEnv = { ...env };
    delete initEnv.GIT_DIR;
    delete initEnv.GIT_WORK_TREE;
    await fs.mkdir(env.GIT_TEMPLATE_DIR, { recursive: true });
    await fs.mkdir(path.join(path.dirname(env.GIT_CONFIG_GLOBAL), "hooks"), { recursive: true });
    await fs.writeFile(env.GIT_CONFIG_GLOBAL, "");

    const runGit = (args, commandEnv = env) => {
      const result = spawnSync("git", args, { cwd: workspace, env: commandEnv, encoding: "utf8", windowsHide: true });
      assert.equal(result.status, 0, result.stderr || result.error?.message);
      return result.stdout;
    };
    runGit(["init", "--bare", `--template=${env.GIT_TEMPLATE_DIR}`, gitDir], initEnv);
    runGit(["config", "user.name", "Hermes Worker Snapshot"]);
    runGit(["config", "user.email", "hermes-worker@localhost"]);
    runGit(["config", "core.hooksPath", path.join(path.dirname(env.GIT_CONFIG_GLOBAL), "hooks")]);
    runGit(["add", "--all"]);
    runGit(["commit", "--allow-empty", "-m", "Disposable baseline"]);

    assert.equal(env.GIT_CONFIG_NOSYSTEM, "1");
    assert.equal(env.GIT_CONFIG_COUNT, "0");
    assert.equal(env.GIT_CONFIG_GLOBAL, path.join(path.dirname(gitDir), "git-isolation", "global.config"));
    assert.equal(Object.hasOwn(env, "GIT_CONFIG_PARAMETERS"), false);
    assert.equal(Object.hasOwn(env, "GIT_CONFIG_KEY_0"), false);
    assert.equal(await fs.stat(marker).then(() => true, () => false), false);
  } finally {
    await fs.rm(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 50 });
  }
});

test("snapshot diff includes ignored outputs and reports the exact apply path set", async () => {
  const { collectSnapshotDiff, initializeSnapshot } = await import("./runtime.mjs");
  assert.equal(typeof collectSnapshotDiff, "function");
  assert.equal(typeof initializeSnapshot, "function");

  const root = await fs.mkdtemp(path.join(os.tmpdir(), "hermes-ignored-diff-test-"));
  const workspace = path.join(root, "workspace");
  const gitDir = path.join(root, "snapshot.git");
  try {
    await fs.mkdir(path.join(workspace, "build"), { recursive: true });
    await fs.writeFile(path.join(workspace, ".gitignore"), "build/\n");
    await fs.writeFile(path.join(workspace, "source.txt"), "before\n");
    await initializeSnapshot(gitDir, workspace);

    await fs.writeFile(path.join(workspace, "source.txt"), "after\n");
    await fs.writeFile(path.join(workspace, "build", "worker-output.txt"), "ignored output\n");
    const { diff, changedPaths } = await collectSnapshotDiff(gitDir, workspace);
    assert.deepEqual(changedPaths, ["build/worker-output.txt", "source.txt"]);
    assert.ok(diff.includes("build/worker-output.txt"));
    assert.ok(diff.includes("ignored output"));
  } finally {
    await fs.rm(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 50 });
  }
});

test("workspace input paths stay relative and exclude host config or secrets", () => {
  assert.equal(validateRelativePath("src/worker.py"), "src/worker.py");
  for (const path of ["../outside.txt", "/etc/passwd", "C:\\Users\\me\\.env", ".git/config", ".env", "secrets/key.pem", "node_modules/pkg/index.js", "credentials.json", "config/secret-token.json", "service-account.json", "settings.env.local", ".netrc", ".envrc", ".envrc.local", ".bashrc", ".bash_profile", ".zshrc", ".config/gh/hosts.yml", ".config/gcloud/application_default_credentials.json", ".config/azure/azureProfile.json"]) {
    assert.throws(() => validateRelativePath(path), Error, `expected rejection for ${path}`);
  }
});

test("apply rechecks moved backups, avoids backup collisions, and never overwrites concurrent files", async () => {
  const { applyCandidateFiles } = await import("./runtime.mjs");
  assert.equal(typeof applyCandidateFiles, "function");
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "hermes-apply-race-test-"));
  const target = path.join(root, "worker.txt");
  const before = Buffer.from("before\\n");
  const after = Buffer.from("candidate\\n");
  const makeCandidate = (runId) => {
    const diff = "diff --git a/worker.txt b/worker.txt\\n";
    const candidate = {
      projectRoot: root,
      runId,
      diff,
      diffSha256: diffDigest(diff),
      changedFiles: ["worker.txt"],
      allowedOutputPaths: ["worker.txt"],
      baseFiles: new Map([["worker.txt", contentDigest(before)]]),
      afterFiles: new Map([["worker.txt", after]]),
    };
    candidate.applyManifestSha256 = testApplyManifestDigest(candidate);
    return candidate;
  };
  try {
    await fs.writeFile(target, before);
    await assert.rejects(
      applyCandidateFiles(makeCandidate("run-race"), {
        beforeBackup: async () => fs.writeFile(target, "concurrent edit\\n"),
      }),
      /base file changed during apply/i,
    );
    assert.equal(await fs.readFile(target, "utf8"), "concurrent edit\\n");

    await fs.writeFile(target, before);
    await assert.rejects(
      applyCandidateFiles(makeCandidate("run-moved-write"), {
        afterBackup: async (_relative, _target, backup) => fs.writeFile(backup, "concurrent descriptor write\\n"),
      }),
      /backup changed during apply/i,
    );
    assert.equal(await fs.readFile(target, "utf8"), "concurrent descriptor write\\n");
    assert.equal((await fs.readdir(root)).some((name) => name.startsWith(".hermes-backups-run-moved-write-")), false);

    await fs.writeFile(target, before);
    const collisionPath = path.join(root, ".hermes-backup-run-collision-0");
    await fs.writeFile(collisionPath, "keep this pre-existing file\\n");
    await applyCandidateFiles(makeCandidate("run-collision"));
    assert.equal(await fs.readFile(target, "utf8"), "candidate\\n");
    assert.equal(await fs.readFile(collisionPath, "utf8"), "keep this pre-existing file\\n");

    await fs.writeFile(target, before);
    await assert.rejects(
      applyCandidateFiles(makeCandidate("run-appeared"), {
        beforeInstall: async () => fs.writeFile(target, "concurrent creation\\n"),
      }),
      /already changed|appeared during apply/i,
    );
    assert.equal(await fs.readFile(target, "utf8"), "concurrent creation\\n");
    const backupDirs = (await fs.readdir(root)).filter((name) => name.startsWith(".hermes-backups-run-appeared-"));
    assert.equal(backupDirs.length, 1);
    const [backupName] = await fs.readdir(path.join(root, backupDirs[0]));
    assert.equal(await fs.readFile(path.join(root, backupDirs[0], backupName), "utf8"), "before\\n");
  } finally {
    await fs.rm(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 50 });
  }
});

test("cleanup attempts every tracked resource and retains failures for shutdown retry", async () => {
  const resources = new Set(["network:net-1", "container:relay-1", "container:worker-1"]);
  const attempted = [];
  const errors = await cleanupActiveResources(resources, async (kind, name) => {
    attempted.push(`${kind}:${name}`);
    return name === "relay-1" ? "relay cleanup failed" : null;
  });
  assert.deepEqual(attempted, ["container:worker-1", "container:relay-1", "network:net-1"]);
  assert.deepEqual(errors, ["relay cleanup failed"]);
  assert.deepEqual([...resources], ["container:relay-1"]);
});

test("approval binds to the exact run and diff digest", () => {
  const runId = "run-123";
  const diff = "--- a/file.txt\n+++ b/file.txt\n";
  const digest = diffDigest(diff);
  const candidate = { runId, diff, diffSha256: digest };
  assert.match(digest, /^[0-9a-f]{64}$/);
  assert.equal(assertFreshApproval(candidate, runId, digest), true);
  assert.throws(() => assertFreshApproval(candidate, runId, "0".repeat(64)), /changed/i);
  assert.throws(() => assertFreshApproval(candidate, "run-old", digest), /unknown|stale|changed/i);
});

test("Hermes task ledger allows one first attempt and requires Luna diagnosis for attempt two", async () => {
  const { createHermesAttemptLedger } = await import("./core.mjs");
  const ledger = createHermesAttemptLedger();
  const first = {
    taskId: "task-1",
    attempt: 1,
    objective: "Update the parser behavior",
    hypothesis: "The parser misses escaped delimiters",
    scope: "parser module and focused tests",
  };
  ledger.beginAttempt(first);
  ledger.finishAttempt({ taskId: "task-1", runId: "run-1", exitCode: 1 });

  assert.throws(() => ledger.beginAttempt({ ...first, attempt: 2, previousRunId: "run-1" }), /Luna.*review/i);
  const lunaDiagnosis = "Escaped delimiters are consumed before tokenization.";
  const correction = "Move escape handling before delimiter scanning and add a regression test.";
  ledger.recordReview({ taskId: "task-1", runId: "run-1", verdict: "correction_required", lunaDiagnosis, correction });
  assert.throws(() => ledger.beginAttempt({ ...first, attempt: 2, previousRunId: "run-1", lunaDiagnosis, correction: "Different correction text that is not the reviewed correction." }), /exact diagnosis and correction/i);
  assert.equal(ledger.beginAttempt({ ...first, attempt: 2, previousRunId: "run-1", lunaDiagnosis, correction }).attempt, 2);
});

test("Hermes task ledger blocks a third equivalent attempt but allows a revised successor", async () => {
  const { createHermesAttemptLedger } = await import("./core.mjs");
  const ledger = createHermesAttemptLedger();
  const first = {
    taskId: "task-2",
    attempt: 1,
    objective: "Fix parser delimiter handling",
    hypothesis: "Escaping must be processed before scanning",
    scope: "src/parser.mjs and src/parser.test.mjs",
  };
  ledger.beginAttempt(first);
  ledger.finishAttempt({ taskId: "task-2", runId: "run-2a", exitCode: 1 });
  const diagnosis = "The first patch still tokenizes escaped delimiters too early.";
  const correction = "Change the tokenizer order and add a regression case.";
  ledger.recordReview({ taskId: "task-2", runId: "run-2a", verdict: "correction_required", lunaDiagnosis: diagnosis, correction });
  ledger.beginAttempt({ ...first, attempt: 2, previousRunId: "run-2a", lunaDiagnosis: diagnosis, correction });
  ledger.finishAttempt({ taskId: "task-2", runId: "run-2b", exitCode: 1 });
  ledger.recordReview({
    taskId: "task-2",
    runId: "run-2b",
    verdict: "correction_required",
    lunaDiagnosis: "The second attempt still failed the escaped delimiter regression.",
    correction: "Pause this task and replace the tokenizer strategy after root-cause analysis.",
  });

  assert.throws(() => ledger.beginAttempt({ ...first, taskId: "task-2-equivalent", attempt: 1 }), /blocked|equivalent|supersed/i);
  assert.throws(() => ledger.beginAttempt({ ...first, taskId: "task-2-whitespace-variant", objective: "Fix parser delimiter\nhandling", attempt: 1 }), /blocked|equivalent|supersed/i);
  assert.throws(() => ledger.beginAttempt({
    taskId: "task-2-successor-bad",
    attempt: 1,
    objective: first.objective,
    hypothesis: first.hypothesis,
    scope: first.scope,
    supersedesTaskId: "task-2",
    rootCauseAnalysis: "The previous approach was insufficient.",
  }), /hypothesis.*scope|revised/i);

  assert.equal(ledger.beginAttempt({
    taskId: "task-2-successor",
    attempt: 1,
    objective: first.objective,
    hypothesis: "Parse escapes in a pre-tokenization normalization pass",
    scope: "src/normalizer.mjs and src/normalizer.test.mjs",
    supersedesTaskId: "task-2",
    rootCauseAnalysis: "The tokenizer architecture makes local delimiter changes unsafe; normalization must happen first.",
  }).attempt, 1);
});

test("apply revalidates the output allowlist before writing files", async () => {
  const { applyCandidateFiles } = await import("./runtime.mjs");
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "hermes-apply-allowlist-test-"));
  const target = path.join(root, "allowed.txt");
  const before = Buffer.from("before\\n");
  const candidate = {
    runId: "allowlist-run",
    projectRoot: root,
    diff: "diff --git a/allowed.txt b/allowed.txt\\n",
    diffSha256: diffDigest("diff --git a/allowed.txt b/allowed.txt\\n"),
    changedFiles: ["allowed.txt"],
    allowedOutputPaths: ["allowed.txt"],
    baseFiles: new Map([["allowed.txt", contentDigest(before)]]),
    afterFiles: new Map([["allowed.txt", Buffer.from("approved\\n")]]),
  };
  candidate.applyManifestSha256 = testApplyManifestDigest(candidate);
  try {
    await fs.writeFile(target, before);
    await assert.rejects(
      applyCandidateFiles(candidate, { beforePathValidation: async () => { candidate.allowedOutputPaths = []; } }),
      /allowedOutputPaths|allowlist|manifest|output path/i,
    );
    assert.equal(await fs.readFile(target, "utf8"), "before\\n");
    assert.equal((await fs.readdir(root)).some((name) => name.startsWith(".hermes-backups-allowlist-run-")), false);
  } finally {
    await fs.rm(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 50 });
  }
});

test("allowed output paths are explicit, normalized, and reject worker-added paths", async () => {
  const { validateAllowedOutputPaths } = await import("./core.mjs");
  assert.equal(validateAllowedOutputPaths(["src/parser.mjs"], ["src/parser.mjs", "src/parser.test.mjs"]), true);
  assert.throws(() => validateAllowedOutputPaths(["src/parser.mjs", "outside.txt"], ["src/parser.mjs"]), /outside.*allowed|not.*allow/i);
  assert.throws(() => validateAllowedOutputPaths(["src/parser.mjs"], ["../outside.txt"]), /traversal/i);
  assert.throws(() => validateAllowedOutputPaths(["src/parser.mjs"], ["src/parser.mjs", "src/parser.mjs"]), /duplicate/i);
});

test("Hermes worker context contains the bounded executor task, not Luna coordinator instructions", async () => {
  const { buildHermesWorkerTask } = await import("./core.mjs");
  const { buildHermesTaskFileContents } = await import("./runtime.mjs");
  const taskText = buildHermesWorkerTask({
    taskId: "worker-context-1",
    attempt: 1,
    objective: "Fix one parser regression",
    hypothesis: "Escape processing occurs too late",
    scope: "src/parser.mjs and its focused test",
    allowedOutputPaths: ["src/parser.mjs", "src/parser.test.mjs"],
    task: "Fix the escaped-delimiter bug and run its focused test.",
  });
  const context = buildHermesTaskFileContents(taskText, ["src/parser.mjs", "src/parser.test.mjs"]);
  assert.match(context, /technical executor only/i);
  assert.match(context, /Task ID: worker-context-1/);
  assert.match(context, /Only create, modify, or delete these output paths/);
  assert.doesNotMatch(context, /You are Luna|coordinate Pi Subagents|choose whether to delegate|Luna is the architect/i);
});

test("Luna acceptance is required before apply and closes retry authority", async () => {
  const { createHermesAttemptLedger } = await import("./core.mjs");
  const ledger = createHermesAttemptLedger();
  const task = { taskId: "task-accepted", attempt: 1, objective: "Fix a parser bug", hypothesis: "Escaping is handled too late", scope: "parser and focused test" };
  ledger.beginAttempt(task);
  ledger.finishAttempt({ taskId: task.taskId, runId: "run-accepted", exitCode: 0 });
  assert.throws(() => ledger.assertCanApply({ taskId: task.taskId, runId: "run-accepted" }), /Luna must accept/i);
  ledger.recordReview({ taskId: task.taskId, runId: "run-accepted", verdict: "accepted" });
  assert.equal(ledger.assertCanApply({ taskId: task.taskId, runId: "run-accepted" }), true);
  assert.throws(() => ledger.beginAttempt({ ...task, attempt: 2, previousRunId: "run-accepted", lunaDiagnosis: "An accepted run needs no correction.", correction: "No retry should be allowed after acceptance." }), /Attempt two is unavailable/i);
  assert.equal(ledger.markApplied({ taskId: task.taskId, runId: "run-accepted" }), true);
  assert.throws(() => ledger.assertCanApply({ taskId: task.taskId, runId: "run-accepted" }), /Luna must accept/i);
});
