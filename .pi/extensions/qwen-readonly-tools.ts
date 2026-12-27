/**
 * qwen-readonly-tools.ts - Read-Only Tools for Qwen Analysis Child Agent
 * 
 * T1 Controlled Delegation Protocol - Tool Implementation
 * Coverage: S2, S3, S4, S6, S8, S10
 * 
 * Uses ONLY Node.js fs APIs (no child_process, no shell execution).
 * Implements read operations with proper path validation and security checks.
 */

import { Type } from 'typebox';
import type { ExtensionAPI, Static } from '@earendil-works/pi-coding-agent';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { realpathSync, accessSync, constants } from 'node:fs';

// Import policy module for shared validation and security checks
import { validatePath as policyValidatePath } from './qwen-policy.mjs';
import { registerQwenToolInventoryGuard } from './qwen-tools-startup.mjs';

// ============================================================================
// SECURITY CONSTANTS
// ============================================================================

const PROJECT_ROOT = process.cwd();

/**
 * Forbidden path patterns - these paths are ALWAYS denied.
 */
const FORBIDDEN_PATTERNS = [
  /\.env(?:\.[^/]+)?$/,              // .env and variants
  /\.mcp\.json$/,                    // MCP configuration
  /\.qwen(?:\/|$)/,                  // Qwen settings directory
  /credentials|secrets|passwords/i,  // Credential storage paths
  /key\.pem|private[^\/]*\.key/i,    // Cryptographic keys
  /token\.json|secret\.env/i,        // Auth tokens
];

// ============================================================================
// PATH VALIDATION - PURE SECURITY LAYER
// ============================================================================

/**
 * Validate a requested path for security before any filesystem access.
 * Returns validation result with error messages on failure.
 * 
 * @param {string} requestedPath - Path requested by agent
 * @returns {{ valid: boolean; resolved?: string; error?: string }}
 */
export function validatePath(requestedPath: string): { valid: boolean; resolved?: string; error?: string } {
  const trimmed = requestedPath.trim();

  // Reject obvious traversal before any processing
  if (/^\.\.\/|\.\.[\\/]/.test(trimmed)) {
    return {
      valid: false,
      error: `Traversal pattern rejected: ${requestedPath}`,
    };
  }

  let resolvedPath: string;

  try {
    // Resolve relative to project root (absolute safe path)
    const fullPath = path.resolve(PROJECT_ROOT, trimmed);
    resolvedPath = path.normalize(fullPath);

    // Must be within project root with boundary check
    if (!resolvedPath.startsWith(path.join(PROJECT_ROOT) + path.sep) && 
        resolvedPath !== PROJECT_ROOT) {
      return {
        valid: false,
        error: `Path escapes project boundary: ${requestedPath}`,
      };
    }

  } catch (error) {
    const errorMsg = error instanceof Error ? error.message : 'Unknown error';
    return {
      valid: false,
      error: `Invalid path: ${requestedPath} - ${errorMsg}`,
    };
  }

  // Check forbidden patterns BEFORE filesystem access
  for (const pattern of FORBIDDEN_PATTERNS) {
    if (pattern.test(resolvedPath) || pattern.test(requestedPath)) {
      return {
        valid: false,
        error: `Forbidden path blocked: ${requestedPath}`,
      };
    }
  }

  // Verify symlinks don't escape project boundary
  try {
    const realPath = realpathSync(resolvedPath);
    if (!realPath.startsWith(path.join(PROJECT_ROOT) + path.sep) && 
        realPath !== PROJECT_ROOT) {
      return {
        valid: false,
        error: `Symlink escape blocked: ${requestedPath} -> ${realPath}`,
      };
    }
  } catch (e) {
    // File/directory doesn't exist - path itself is still checked
    if (!resolvedPath.startsWith(path.join(PROJECT_ROOT) + path.sep)) {
      return {
        valid: false,
        error: `Path unsafe or symlink target escapes: ${requestedPath}`,
      };
    }
  }

  return {
    valid: true,
    resolved: resolvedPath,
  };
}

// ============================================================================
// READ-ONLY TOOL PARAMETERS
// ============================================================================

/** Parameters for read file operation */
export const QwenReadParams = Type.Object({
  path: Type.String({ description: 'File path relative to project root' }),
});

/** Parameters for grep search operation */
export const QwenGrepParams = Type.Object({
  pattern: Type.String({ description: 'Pattern to search for (regex)' }),
  path: Type.Optional(Type.String({ description: 'Search location (default: project root)' })),
});

/** Parameters for find operation */
export const QwenFindParams = Type.Object({
  pattern: Type.String({ description: 'File pattern to match' }),
  path: Type.Optional(Type.String({ description: 'Root directory to search' })),
});

/** Parameters for ls directory listing */
export const QwenLsParams = Type.Object({
  path: Type.Optional(Type.String({ description: 'Directory to list (default: project root)' })),
});

// ============================================================================
// READ-ONLY TOOL IMPLEMENTATIONS - PURE NODE APIS
// ============================================================================

/**
 * Execute read file operation securely using Node fs APIs only.
 */
export async function executeQwenRead(
  _toolCallId: string,
  params: Static<typeof QwenReadParams>,
  _signal: AbortSignal,
  onUpdate: ((partial: unknown) => void) | undefined,
): Promise<{ content: Array<{ type: 'text'; text: string }>; details: Record<string, unknown> }> {
  const validation = policyValidatePath(params.path, process.cwd());

  if (!validation.valid) {
    return {
      content: [{ type: 'text', text: `Access denied: ${validation.error}` }],
      details: {},
    };
  }

  try {
    const absolutePath = validation.resolved!;

    // Verify it's a regular file before reading
    const stat = fs.statSync(absolutePath);
    if (!stat.isFile()) {
      return {
        content: [{ type: 'text', text: `Not a file: ${params.path}` }],
        details: {},
      };
    }

    // Read file contents with size limit
    const MAX_SIZE = 50000;
    let content: string;
    
    if (stat.size > MAX_SIZE) {
      const partial = fs.readFileSync(absolutePath, { encoding: 'utf8' });
      content = `${partial.slice(0, MAX_SIZE)}\n\n[File truncated: ${stat.size} bytes total]`;
    } else {
      content = fs.readFileSync(absolutePath, 'utf8');
    }

    return {
      content: [{ type: 'text', text: content }],
      details: {
        path: params.path,
        size: stat.size,
        successful: true,
      },
    };
  } catch (error) {
    const errorMsg = error instanceof Error ? error.message : 'Unknown error';
    
    // Permission denied is common for sensitive paths - report it safely
    if ((error as NodeJS.ErrnoException).code === 'EACCES') {
      return {
        content: [{ type: 'text', text: `Permission denied accessing: ${params.path}` }],
        details: {},
      };
    }

    return {
      content: [{ type: 'text', text: `Read failed for ${params.path}: ${errorMsg}` }],
      details: {},
    };
  }
}

/**
 * Execute grep search operation using Node fs APIs only.
 * No shell execution - manual pattern matching over file contents.
 */
export async function executeQwenGrep(
  _toolCallId: string,
  params: Static<typeof QwenGrepParams>,
  _signal: AbortSignal,
  onUpdate: ((partial: unknown) => void) | undefined,
): Promise<{ content: Array<{ type: 'text'; text: string }>; details: Record<string, unknown> }> {
  const searchRoot = params.path || '.';
  const validation = policyValidatePath(searchRoot, process.cwd());

  if (!validation.valid) {
    return {
      content: [{ type: 'text', text: `Search denied: ${validation.error}` }],
      details: {},
    };
  }

  try {
    const pattern = new RegExp(params.pattern, 'm');
    let searchPath = validation.resolved!;

    // If searching directory, find files first
    if (fs.statSync(searchPath).isDirectory()) {
      searchPath = PROJECT_ROOT; // Always search from project root
    }

    const results: string[] = [];
    await scanAndSearch(PROJECT_ROOT, pattern, results);

    let displayResult = '';
    if (results.length === 0) {
      displayResult = `No matches found for "${params.pattern}"`;
    } else if (results.length === 1) {
      displayResult = results[0];
    } else {
      const preview = results.slice(0, 50).join('\n');
      const remaining = results.length - 50;
      displayResult = `${preview}\n\n[...and ${remaining} more matches]`;
    }

    return {
      content: [{ type: 'text', text: displayResult }],
      details: {
        pattern: params.pattern,
        searchRoot,
        matchCount: results.length,
        successful: true,
      },
    };
  } catch (error) {
    const errorMsg = error instanceof Error ? error.message : 'Unknown error';
    return {
      content: [{ type: 'text', text: `Search failed: ${errorMsg}` }],
      details: {},
    };
  }
}

/**
 * Execute find operation using Node fs APIs only.
 */
export async function executeQwenFind(
  _toolCallId: string,
  params: Static<typeof QwenFindParams>,
  _signal: AbortSignal,
  onUpdate: ((partial: unknown) => void) | undefined,
): Promise<{ content: Array<{ type: 'text'; text: string }>; details: Record<string, unknown> }> {
  const searchRoot = params.path || '.';
  const validation = policyValidatePath(searchRoot, process.cwd());

  if (!validation.valid) {
    return {
      content: [{ type: 'text', text: `Search denied: ${validation.error}` }],
      details: {},
    };
  }

  try {
    let files: string[] = [];
    const pattern = params.pattern || '*';
    
    await scanFiles(PROJECT_ROOT, pattern, files);

    let displayResult = '';
    if (files.length === 0) {
      displayResult = 'No files found matching pattern';
    } else if (files.length <= 100) {
      displayResult = files.join('\n');
    } else {
      const preview = files.slice(0, 50).join('\n');
      const remaining = files.length - 50;
      displayResult = `${preview}\n\n[...and ${remaining} more files]`;
    }

    return {
      content: [{ type: 'text', text: displayResult }],
      details: {
        pattern,
        searchRoot,
        fileCount: files.length,
        successful: true,
      },
    };
  } catch (error) {
    const errorMsg = error instanceof Error ? error.message : 'Unknown error';
    return {
      content: [{ type: 'text', text: `Find failed: ${errorMsg}` }],
      details: {},
    };
  }
}

/**
 * Execute ls directory listing using Node fs APIs only.
 */
export async function executeQwenLs(
  _toolCallId: string,
  params: Static<typeof QwenLsParams>,
  _signal: AbortSignal,
  onUpdate: ((partial: unknown) => void) | undefined,
): Promise<{ content: Array<{ type: 'text'; text: string }>; details: Record<string, unknown> }> {
  const targetPath = params.path || '.';
  const validation = policyValidatePath(targetPath, process.cwd());

  if (!validation.valid) {
    return {
      content: [{ type: 'text', text: `Listing denied: ${validation.error}` }],
      details: {},
    };
  }

  try {
    const absolutePath = validation.resolved!;
    
    // Verify it's a directory
    const stat = fs.statSync(absolutePath);
    if (!stat.isDirectory()) {
      return {
        content: [{ type: 'text', text: `Not a directory: ${targetPath}` }],
        details: {},
      };
    }

    // List directory contents using Node API only
    const items = fs.readdirSync(absolutePath, { withFileTypes: true });
    
    const displayItems = items.map(entry => {
      const type = entry.isDirectory() ? 'DIR' : 'FILE';
      return `${type.padEnd(5)} ${entry.name}`;
    });

    let displayText = '';
    if (items.length === 0) {
      displayText = '(empty directory)';
    } else if (items.length <= 100) {
      displayText = displayItems.join('\n');
    } else {
      const preview = displayItems.slice(0, 50).join('\n');
      const remaining = items.length - 50;
      displayText = `${preview}\n\n[...and ${remaining} more items]`;
    }

    return {
      content: [{ type: 'text', text: displayText }],
      details: {
        path: targetPath,
        itemCount: items.length,
        successful: true,
      },
    };
  } catch (error) {
    const errorMsg = error instanceof Error ? error.message : 'Unknown error';
    return {
      content: [{ type: 'text', text: `List failed for ${targetPath}: ${errorMsg}` }],
      details: {},
    };
  }
}

// ============================================================================
// HELPER FUNCTIONS - FILESYSTEM TRAVERSAL WITHOUT SHELL
// ============================================================================

/**
 * Recursively scan directory and search file contents.
 */
async function scanAndSearch(
  rootDir: string,
  pattern: RegExp,
  results: string[]
): Promise<void> {
  const limit = 1000; // Prevent infinite scanning
  let entriesProcessed = 0;

  async function recurse(currentPath: string) {
    if (entriesProcessed >= limit) return;

    try {
      const items = fs.readdirSync(currentPath, { withFileTypes: true });

      for (const item of items) {
        entriesProcessed++;
        const fullPath = path.join(currentPath, item.name);

        try {
          if (item.isDirectory()) {
            // Skip hidden and sensitive directories
            if (!['.git', '.svn', 'node_modules', '.qwen'].includes(item.name)) {
              recurse(fullPath);
            }
          } else if (item.isFile()) {
            // Check file doesn't match forbidden patterns
            let matched = false;
            for (const forbidden of FORBIDDEN_PATTERNS) {
              if (forbidden.test(fullPath)) {
                matched = true;
                break;
              }
            }

            if (!matched && entriesProcessed <= limit) {
              const content = fs.readFileSync(fullPath, 'utf8');
              const lines = content.split('\n');
              
              for (let i = 0; i < lines.length; i++) {
                if (pattern.test(lines[i]) && results.length < 1000) {
                  const relative = path.relative(PROJECT_ROOT, fullPath);
                  results.push(`${relative}:${i + 1}: ${lines[i].trim()}`);
                }
              }
            }
          }
        } catch (e) {
          // Skip files we can't read
        }
      }
    } catch (e) {
      // Skip directories we can't read
    }
  }

  await recurse(rootDir);
}

/**
 * Find files matching pattern using Node APIs only.
 */
async function scanFiles(
  rootDir: string,
  pattern: string,
  results: string[]
): Promise<void> {
  const limit = 1000; // Prevent infinite scanning
  let entriesProcessed = 0;

  async function recurse(currentPath: string) {
    if (entriesProcessed >= limit) return;

    try {
      const items = fs.readdirSync(currentPath, { withFileTypes: true });

      for (const item of items) {
        entriesProcessed++;
        const fullPath = path.join(currentPath, item.name);

        if (item.isDirectory()) {
          // Skip sensitive directories
          if (!['.git', '.svn', 'node_modules', '.qwen'].includes(item.name)) {
            recurse(fullPath);
          }
        } else if (item.isFile() && entriesProcessed <= limit) {
          // Check file doesn't match forbidden patterns
          let blocked = false;
          for (const forbidden of FORBIDDEN_PATTERNS) {
            if (forbidden.test(fullPath)) {
              blocked = true;
              break;
            }
          }

          if (!blocked && matchesPattern(item.name, pattern)) {
            results.push(fullPath);
          }
        }
      }
    } catch (e) {
      // Skip inaccessible directories
    }
  }

  await recurse(rootDir);
}

/**
 * Simple glob-like pattern matching for file names.
 */
function matchesPattern(filename: string, pattern: string): boolean {
  if (pattern === '*') return true;
  
  const regex = new RegExp(
    '^' + 
    pattern.replace(/\*/g, '.*').replace(/\?/g, '.') + 
    '$',
    'i'
  );
  
  return regex.test(filename);
}

// ============================================================================
// EXPORTED HELPERS FOR TOOL REGISTRATION
// ============================================================================

/**
 * Register a read-only tool with the extension.
 * This is a wrapper that ensures the tool cannot be used for write operations.
 */
export function registerReadOnlyTool(
  pi: ExtensionAPI,
  name: string,
  description: string,
  parameters: import('typebox').TSchema,
  executeFunc: (...args: unknown[]) => Promise<{ content: unknown; details: unknown }>
): void {
  pi.registerTool({
    name,
    label: `${name} (read-only)`,
    description: `${description}. READ ONLY - This tool cannot write or execute commands. Qwen analysis only.`,
    parameters,
    async execute(_toolCallId, params, signal, onUpdate, _ctx) {
      return await executeFunc(_toolCallId, params, signal, onUpdate as any);
    },
  });
}

/**
 * Get list of all read-only tools defined in this module.
 */
export function getReadTools(): Array<{ name: string; description: string }> {
  return [
    { name: 'qwen_read', description: 'Read file contents (read-only)' },
    { name: 'qwen_grep', description: 'Search file contents for patterns' },
    { name: 'qwen_find', description: 'Find files by pattern' },
    { name: 'qwen_ls', description: 'List directory contents' },
  ];
}

/**
 * Get security summary of this module's capabilities.
 */
export function getSecuritySummary(): { readOnly: boolean; tools: string[]; blocked: string[] } {
  return {
    readOnly: true,
    tools: ['qwen_read', 'qwen_grep', 'qwen_find', 'qwen_ls'],
    blocked: ['write', 'edit', 'bash', 'mcp', 'exec', 'shell', 'process'],
  };
}

// ============================================================================
// DEFAULT EXPORT - EXTENSION REGISTRATION WITH INVENTORY VERIFICATION
// ============================================================================

/**
 * Default extension export - registers only the four unique read-only tools.
 * Verifies the final tool inventory after Pi initializes its runtime.
 */
export default function (pi: ExtensionAPI) {
  console.log('[Qwen-Tools] Registering read-only tools for Qwen analysis child');
  
  // Register the guard now; it reads action methods only from session_start.
  registerQwenToolInventoryGuard(pi);

  // Register the four unique read-only tools
  registerReadOnlyTool(
    pi,
    'qwen_read',
    'Read file contents (read-only, project-scoped)',
    QwenReadParams,
    executeQwenRead
  );
  
  registerReadOnlyTool(
    pi,
    'qwen_grep',
    'Search file contents for patterns (recursive)',
    QwenGrepParams,
    executeQwenGrep
  );
  
  registerReadOnlyTool(
    pi,
    'qwen_find',
    'Find files by pattern (recursive, case-insensitive glob)',
    QwenFindParams,
    executeQwenFind
  );
  
  registerReadOnlyTool(
    pi,
    'qwen_ls',
    'List directory contents (project-scoped, symlink-protected)',
    QwenLsParams,
    executeQwenLs
  );
  
  console.log('[Qwen-Tools] Read-only tools registered: qwen_read, qwen_grep, qwen_find, qwen_ls');
}
