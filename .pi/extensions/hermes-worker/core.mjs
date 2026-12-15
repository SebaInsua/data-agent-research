import crypto from "node:crypto";
import path from "node:path";

const DENIED_SEGMENTS = new Set([
  ".git", ".pi", ".qwen", ".ssh", ".aws", ".docker", "node_modules", "vendor", "secrets", "credentials",
]);
const DENIED_NAMES = /^(?:\.env(?:\..*)?|.*\.env(?:\..*)?|\.npmrc|\.pypirc|\.netrc|id_rsa|id_ed25519|service[-_]account(?:\..*)?|.*\.(?:pem|key|p12|pfx))$/i;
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
