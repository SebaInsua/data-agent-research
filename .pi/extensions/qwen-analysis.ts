/**
 * qwen-analysis.ts - Parent Extension for Qwen Child Agent Launcher
 * 
 * T1 Controlled Delegation Protocol - Parent Extension Entry Point
 * Coverage: S1, S3, S4, S8
 * 
 * This extension:
 * 1. Registers /qwen-analysis command that spawns a child process
 * 2. Passes isolation flags (--no-mcp, --no-extensions, etc.)
 * 3. Specifies exact read-only tool set for child via -e flag
 * 4. Does NOT hook into parent session's tool permissions
 * 5. Does NOT intercept Luna's tool calls
 */

import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import * as path from 'node:path';
import * as fs from 'node:fs';
import { resolvePiInvocation } from './qwen-launcher.mjs';

// ============================================================================
// CHILD AGENT CONFIGURATION
// ============================================================================

/**
 * Unique child-only tool names to prevent bypassing built-in tools.
 */
const QWEN_CHILD_TOOL_NAMES = ['qwen_read', 'qwen_grep', 'qwen_find', 'qwen_ls'];

/**
 * Remote worker endpoint (second PC). Inference must never run on the
 * orchestrator's local GPU; the local Ollama is intentionally unused.
 */
const QWEN_WORKER_BASE_URL = 'http://192.168.0.116:11434';

/**
 * Concurrency guard: at most one analysis child at a time.
 */
let qwenChildActive = false;

/**
 * Project-local path to the read-only tools extension file.
 */
const QWEN_READONLY_TOOLS_PATH = path.join(process.cwd(), '.pi/extensions/qwen-readonly-tools.ts');

/**
 * Path to the security policy module for child verification.
 */
const QWEN_POLICY_PATH = path.join(process.cwd(), '.pi/extensions/qwen-policy.mjs');

/**
 * Agent profile documentation.
 */
const QWEN_AGENT_PROFILE = path.join(process.cwd(), '.pi/agents/qwen-analysis.md');

// ============================================================================
// EXTENSION INITIALIZATION - NO SESSION HOOKS THAT AFFECT LUNA
// ============================================================================

export default function (pi: ExtensionAPI) {
  /**
   * Log extension load (for debugging).
   */
  console.log('[Qwen-Analysis] Parent extension loaded');
  console.log('Note: This extension spawns child processes; does not modify session tools.');

  // ========================================================================
  // /qwen-analysis COMMAND - LAUNCHES CHILD WITH ISOLATION
  // ========================================================================

  pi.registerCommand('qwen-analysis', {
    description: 'Launch Qwen analysis agent as a separate child process with read-only tools and no MCP/extensions access. Usage: /qwen-analysis "your question here"',
    
    handler: async (query: string, ctx) => {
      const { spawn } = await import('node:child_process');

      if (!query || query.trim().length === 0) {
        ctx.ui.notify(
          'Usage: /qwen-analysis "your analysis question"',
          'info'
        );
        return;
      }

      if (qwenChildActive) {
        ctx.ui.notify(
          'A Qwen analysis child is already running; wait for it to finish.',
          'warning'
        );
        return;
      }

      // Pre-delegation probe: verify the remote worker is reachable before
      // spawning a child that would otherwise hang on an unreachable model.
      try {
        const probe = await fetch(`${QWEN_WORKER_BASE_URL}/api/version`, {
          signal: AbortSignal.timeout(2000),
        });
        if (!probe.ok) throw new Error(`worker probe status ${probe.status}`);
      } catch (error) {
        ctx.ui.notify(
          `Qwen worker unreachable at ${QWEN_WORKER_BASE_URL}; child not launched. (${error instanceof Error ? error.message : String(error)})`,
          'error'
        );
        return;
      }

      console.log('[Qwen-Analysis] Spawning child process with query:', query.substring(0, 100));

      // Build command to spawn new pi process as child agent
      const args: string[] = [
        // Mode and output format (from samples)
        '--mode', 'json', '-p',           // JSON mode, task provided via -p
        '--no-session',                   // No persistent session for child
        
        // Security isolation flags - CRITICAL (Pi CLI --no-extensions excludes ALL extensions including built-in/discovered; explicit -e paths still load)
        '--no-mcp',                       // Disable MCP servers
        '--no-extensions',                // Disable all discovered/configured/built-in extensions  
        '--no-skills',                    // Disable skills (agent definitions)
        '--no-context-files',             // Disable project context files
        
        // Explicitly load ONLY the read-only tools extension (Pi CLI allows explicit -e paths even with --no-extensions)
        '-e', QWEN_READONLY_TOOLS_PATH,
        
        // Exact tool allowlist for child (replaces default selection, does NOT remove MCP without --no-mcp which is already set)
        '--tools', 'qwen_read,qwen_grep,qwen_find,qwen_ls',
        
        // Specify model for Qwen analysis
        '--model', 'ollama/qwen3.5-9b:32k',

        // User's analysis query as task (Pi CLI -p for inline task)
        '-p', `Task: ${query}`,
      ];
      
      try {
        const invocation = resolvePiInvocation({
          piBin: process.env.PI_BIN,
          execPath: process.execPath,
          argv: process.argv,
          existsSync: fs.existsSync,
        });
        const childArgs = [...invocation.args, ...args];
        console.log('[Qwen-Analysis] Spawn command:', invocation.command, childArgs.join(' '));
        ctx.ui.setStatus('qwen-analysis', 'Spawning Qwen child...');

        const proc = spawn(
          invocation.command,
          childArgs,
          {
            cwd: process.cwd(),
            stdio: ['ignore', 'pipe', 'pipe'],
            env: { ...process.env, QWEN_ANALYSIS_CHILD: '1' },
            shell: false,    // FROM SAMPLES: safe execution, no shell expansion
          }
        );
        qwenChildActive = true;

        let output = '';
        let errorOutput = '';

        proc.stdout.on('data', (data) => {
          const str = data.toString();
          output += str;
          console.log(`[Qwen-Child STDOUT] ${str.trim()}`);
          
          // Update status as child produces output
          ctx.ui.setStatus('qwen-analysis', `Reading: ${str.substring(0, 50)}...`);
        });

        proc.stderr.on('data', (data) => {
          const str = data.toString();
          errorOutput += str;
          console.log(`[Qwen-Child STDERR] ${str.trim()}`);
        });

        proc.on('close', (code, signal) => {
          qwenChildActive = false;
          ctx.ui.setStatus('qwen-analysis', '');

          if (signal) {
            ctx.ui.notify(
              `Qwen child terminated by signal: ${signal}`,
              'error'
            );
            console.log(`[Qwen-Analysis] Child exited via signal: ${signal}`);
          } else if (code !== 0) {
            // Report any non-zero exit or error output
            const hasError = errorOutput.length > 0 || code !== 0;
            
            if (hasError) {
              ctx.ui.notify(
                `Qwen child exit code ${code}\n${errorOutput.trim() || '(no stderr)'}`,
                'error'
              );
            } else {
              // Just show the output
              ctx.ui.notify(output.trim() || '(no output)', 'info');
            }
          } else {
            // Success - show child's output
            ctx.ui.notify(output.trim() || '(no output)', 'info');
          }
        });

        proc.on('error', (spawnError) => {
          qwenChildActive = false;
          ctx.ui.setStatus('qwen-analysis', '');
          const errorMsg = spawnError instanceof Error ? spawnError.message : String(spawnError);
          
          ctx.ui.notify(
            `Failed to spawn Qwen child: ${errorMsg}`,
            'error'
          );
          console.error('[Qwen-Analysis] Spawn error:', errorMsg);
        });

      } catch (error) {
        const errorMsg = error instanceof Error ? error.message : String(error);
        ctx.ui.notify(`Error launching Qwen analysis: ${errorMsg}`, 'error');
        console.error('[Qwen-Analysis] Launch error:', errorMsg);
      }
    },
  });

  // ========================================================================
  // /qwen-status COMMAND - SHOWS CHILD AGENT CONFIGURATION
  // ========================================================================

  pi.registerCommand('qwen-status', {
    description: 'Show Qwen analysis agent configuration and security profile',
    
    handler: async (_args, ctx) => {
      const status = [
        '=== Qwen Analysis Agent Configuration ===',
        '',
        'Child Tools (read-only only):',
        `  - ${QWEN_CHILD_TOOL_NAMES.join('\n  - ')}`,
        '',
        'Isolation Flags:',
        '  --no-mcp                 : MCP servers disabled',
        '  --no-extensions          : All extensions disabled except explicit',
        '  --no-skills              : Agent definitions disabled',
        '  --no-context-files       : Project context files disabled',
        '',
        `Read-only tools file: ${QWEN_READONLY_TOOLS_PATH}`,
        `Policy file: ${QWEN_POLICY_PATH}`,
        `Agent profile: ${QWEN_AGENT_PROFILE}`,
        '',
        'Note: This parent extension does not modify session tool permissions.',
        '      Luna retains full tool access for planning/authorization.',
      ].join('\n');

      ctx.ui.notify(status, 'info');
    },
  });

  // ========================================================================
  // LOG HELPER - VERIFICATION (NO INTERCEPTION OF LUNA'S TOOLS)
  // ========================================================================

  pi.on('session_start', async (_event, ctx) => {
    console.log('[Qwen-Analysis] Session started');
    
    if (ctx.hasUI) {
      ctx.ui.notify(
        'Qwen Analysis Parent loaded. Use /qwen-analysis "query" for child agent.',
        'info'
      );
    }

    // Log loaded tools for audit (without modifying them)
    const activeTools = pi.getActiveTools();
    console.log('[Qwen-Analysis] Active tools:', activeTools.join(', '));
  });

  // ========================================================================
  // NOTE: NO tool_call OR tool_execution HOOKS
  // 
  // We deliberately do NOT add hooks that would intercept Luna's tool calls.
  // The child agent launcher is a separate /qwen-analysis command that spawns
  // an isolated process. Parent tools (Luna) retain full permissions.
  // ========================================================================

  console.log('[Qwen-Analysis] Extension registered - NO session tool interception');
}
