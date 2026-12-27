/**
 * qwen-policy.mjs - Security Policy for Qwen Read-Only Analysis Child Agent
 * 
 * T1 Controlled Delegation Protocol - Pure Policy Layer
 * Coverage: S2, S3, S4, S8, S10
 * 
 * This module exports pure functions that can be tested independently
 * without filesystem dependencies (except where explicitly required).
 */

import { realpathSync } from 'node:fs';
import { join, resolve, normalize, sep } from 'node:path';

// ============================================================================
// EXPLICIT TOOL ALLOWLIST - ONLY THESE TOOLS PERMITTED FOR CHILD
// ============================================================================

/**
 * @type {Set<string>}
 * The exact tool set permitted for the Qwen analysis child.
 * These are UNIQUE CHILD-ONLY NAMES to prevent bypassing built-in tools.
 */
export const ALLOWED_TOOL_SET = new Set([
  'qwen_read',      // Read file contents (custom wrapper)
  'qwen_grep',      // Search patterns (custom implementation)
  'qwen_find',      // Find files (custom implementation)
  'qwen_ls',        // List directory (custom implementation)
]);

/**
 * @type {Set<string>}
 * Forbidden tools that MUST NOT be available to child agent.
 */
export const FORBIDDEN_TOOLS = new Set([
  'write',          // File modification (blocked)
  'edit',           // File editing (blocked)
  'bash',           // Shell execution (blocked)
  'mcp',            // MCP protocol access (blocked)
  'exec',           // Process execution (blocked)
  'shell',          // Shell access (blocked)
  'process',        // Process control (blocked)
]);

// ============================================================================
// FORBIDDEN PATH PATTERNS - SENSITIVE CONFIGURATION SURFACES
// ============================================================================

/**
 * @type {Array<RegExp>}
 * Patterns that define paths which must be denied.
 */
export const FORBIDDEN_PATH_PATTERNS = [
  /\.env(?:\.[^/]+)?$/,              // .env and .env.* files
  /\.mcp\.json$/,                    // MCP server configuration
  /\.qwen(?:\/|$)/,                  // Qwen settings directory
  /credentials|secrets|passwords/i,  // Credential storage
  /key\.pem|private[^\/]*\.key/i,    // Cryptographic keys
  /token\.json|secret\.env/i,        // Authentication tokens
];

// ============================================================================
// PURE POLICY FUNCTIONS - NO SIDE EFFECTS
// ============================================================================

/**
 * Verify that active tool inventory matches the allowlist exactly.
 * FAIL-CLOSED: Throws error immediately for any mismatch (forbidden, unexpected, or missing).
 * 
 * @param {string[]} activeTools - Tools currently available in the agent
 * @throws {Error} If forbidden, unexpected, or missing tools are detected
 */
export function verifyToolInventory(activeTools) {
  const actualSet = new Set(activeTools);
  
  // Check: any forbidden tools present? (FAIL-CLOSED - THROW)
  for (const tool of activeTools) {
    if (FORBIDDEN_TOOLS.has(tool)) {
      throw new Error(
        `SECURITY VIOLATION: Forbidden tool '${tool}' detected! ` +
        `Qwen child agent must not have write/exec capabilities. ` +
        `This is a critical security failure.`
      );
    }
  }

  // Check for unexpected tools (non-allowed but not forbidden) - FAIL-CLOSED, THROW
  const unexpected = [];
  for (const tool of activeTools) {
    if (!ALLOWED_TOOL_SET.has(tool)) {
      unexpected.push(tool);
    }
  }

  if (unexpected.length > 0) {
    throw new Error(
      `SECURITY VIOLATION: Unexpected tools in inventory: ${unexpected.join(', ')}. ` +
      `Qwen child must only have exact allowlist: ${Array.from(ALLOWED_TOOL_SET).join(', ')}`
    );
  }

  // Check for missing required tools - FAIL-CLOSED, THROW
  const missing = [];
  for (const tool of ALLOWED_TOOL_SET) {
    if (!actualSet.has(tool)) {
      missing.push(tool);
    }
  }

  if (missing.length > 0) {
    throw new Error(
      `SECURITY VIOLATION: Missing required tools: ${missing.join(', ')}. ` +
      `Qwen child must have ALL of: ${Array.from(ALLOWED_TOOL_SET).join(', ')}`
    );
  }

  // Exact match - success
  return {
    verified: true,
    allowed: Array.from(ALLOWED_TOOL_SET),
  };
}

/**
 * Validate that a requested path is within project scope and safe.
 * Returns validation result without side effects.
 * Uses platform-safe path operations (Windows/Linux compatible).
 * 
 * @param {string} requestedPath - Path requested by child agent
 * @param {string} projectRoot - Absolute path to project root boundary
 * @returns {{ valid: boolean; resolved?: string; error?: string }}
 */
export function validatePath(requestedPath, projectRoot) {
  let normalizedPath;
  const rootSep = sep; // Platform-specific separator
  
  try {
    // Normalize the requested path first
    if (requestedPath.startsWith('/')) {
      normalizedPath = normalize(requestedPath);
    } else {
      // Treat as relative to current context, then validate against root
      const resolved = resolve(projectRoot, requestedPath);
      normalizedPath = normalize(resolved);
    }
  } catch (error) {
    return {
      valid: false,
      error: `Invalid path format: ${requestedPath}`,
    };
  }

  // Reject obvious traversal patterns before any file access
  if (normalizedPath.includes('..') && !/^\.\./.test(normalizedPath)) {
    // Check if the .. is actually part of a valid relative reference
    // that resolves within the project root
    const parts = normalizedPath.split(rootSep);
    let depth = 0;
    
    for (const part of parts) {
      if (part === '..') {
        depth--;
        if (depth < 0) {
          return {
            valid: false,
            error: `Path traversal blocked: ${requestedPath}`,
          };
        }
      } else if (part !== '.') {
        depth++;
      }
    }
  }

  // Ensure path is within project root boundary (platform-safe)
  const expectedRoot = normalize(projectRoot);
  const rootPrefix = expectedRoot.endsWith(rootSep) ? expectedRoot : expectedRoot + rootSep;
  if (!normalizedPath.startsWith(rootPrefix) && normalizedPath !== expectedRoot) {
    return {
      valid: false,
      error: `Path escapes project boundary: ${requestedPath}`,
    };
  }

  // Check for forbidden patterns (BEFORE any filesystem access)
  const relativePath = normalizedPath.substring(expectedRoot.length + (expectedRoot.endsWith(rootSep) ? 0 : 1));
  for (const pattern of FORBIDDEN_PATH_PATTERNS) {
    if (pattern.test(normalizedPath) || pattern.test(relativePath)) {
      return {
        valid: false,
        error: `Forbidden path denied: ${requestedPath}`,
      };
    }
  }

  // Resolve symlinks and verify they don't escape project (platform-safe)
  try {
    const realPath = realpathSync(normalizedPath);
    const realRootPrefix = expectedRoot.endsWith(rootSep) ? expectedRoot + rootSep : expectedRoot;
    if (!realPath.startsWith(realRootPrefix) && realPath !== expectedRoot) {
      return {
        valid: false,
        error: `Symlink escape blocked: ${requestedPath} -> ${realPath}`,
      };
    }
  } catch (e) {
    // File/directory doesn't exist - that's acceptable for read operations
    // Just verify the resolved path structure is safe
    const rootPrefix = expectedRoot.endsWith(rootSep) ? expectedRoot + rootSep : expectedRoot;
    if (!normalizedPath.startsWith(rootPrefix)) {
      return {
        valid: false,
        error: `Symlink or path escape unsafe: ${requestedPath}`,
      };
    }
  }

  // Path is valid and safe
  return {
    valid: true,
    resolved: normalizedPath,
  };
}

/**
 * Verify Qwen configuration doesn't expose credentials or forbidden capabilities.
 * 
 * @param {Object} config - Configuration object to verify
 * @returns {{ secure: boolean; issues?: string[] }}
 */
export function verifyQwenSecurity(config) {
  const issues = [];
  
  if (!config || typeof config !== 'object') {
    return { secure: true }; // No config is safe
  }

  // Check for credential exposure in configuration
  const sensitiveFields = ['apiKey', 'api_key', 'token', 'password', 'secret'];
  for (const field of sensitiveFields) {
    if (config[field]) {
      issues.push(`Configuration contains sensitive field: ${field}`);
    }
  }

  // Check for MCP access (forbidden)
  if (config.mcp || config.mcpServers || config.MCP) {
    issues.push('Configuration includes MCP access (forbidden for Qwen)');
  }

  // Check for shell/exec capabilities (forbidden)
  const execFields = ['bash', 'exec', 'shell', 'command', 'process'];
  for (const field of execFields) {
    if (config[field]) {
      issues.push(`Configuration includes execution capability: ${field} (forbidden)`);
    }
  }

  return {
    secure: issues.length === 0,
    issues,
  };
}

/**
 * Get the complete security policy configuration.
 * 
 * @returns {{ version: string, toolSet: string[], forbidList: string[] }}
 */
export function getReadOnlyPolicy() {
  return {
    version: '1.0',
    lastUpdated: new Date().toISOString(),
    toolSet: Array.from(ALLOWED_TOOL_SET),
    forbidList: Array.from(FORBIDDEN_TOOLS),
    policyDocumentedIn: '/odd/tasks/controlled-delegation-protocol.md',
  };
}

// ============================================================================
// SECURITY HELPER FUNCTIONS
// ============================================================================

/**
 * Check if a path contains obvious traversal attempts.
 * 
 * @param {string} path - Path to check
 * @returns {boolean}
 */
export function hasTraversalAttempt(path) {
  return /[^\/]\.\.[\/\\]|\.\.[\/\\]$|^(\.\.\/)+/.test(path);
}

/**
 * Normalize a path while preserving project boundary.
 * 
 * @param {string} path - Path to normalize
 * @param {string} projectRoot - Project root for context
 * @returns {string|null} Normalized path or null if invalid
 */
export function safeNormalizePath(path, projectRoot) {
  try {
    const normalized = resolve(projectRoot, path);
    const valid = normalized.startsWith(resolve(projectRoot)) || 
                  normalized === resolve(projectRoot);
    
    return valid ? normalize(normalized) : null;
  } catch (e) {
    return null;
  }
}

// ============================================================================
// AUTO-VERIFICATION ON IMPORT
// ============================================================================

// Verify this policy module itself is secure
try {
  const selfCheck = verifyQwenSecurity({});
  if (!selfCheck.secure) {
    console.error('[qwen-policy] Self-check failed:', selfCheck.issues);
  }
} catch (e) {
  console.error('[qwen-policy] Self-check error:', e.message);
}
