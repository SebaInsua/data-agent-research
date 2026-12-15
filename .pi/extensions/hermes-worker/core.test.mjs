import assert from "node:assert/strict";
import test from "node:test";
import { assertFreshApproval, diffDigest, validateRelativePath } from "./core.mjs";
import { cleanupActiveResources } from "./runtime.mjs";

test("workspace input paths stay relative and exclude host config or secrets", () => {
  assert.equal(validateRelativePath("src/worker.py"), "src/worker.py");
  for (const path of ["../outside.txt", "/etc/passwd", "C:\\Users\\me\\.env", ".git/config", ".env", "secrets/key.pem", "node_modules/pkg/index.js", "credentials.json", "config/secret-token.json", "service-account.json", "settings.env.local", ".netrc"]) {
    assert.throws(() => validateRelativePath(path), Error, `expected rejection for ${path}`);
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
