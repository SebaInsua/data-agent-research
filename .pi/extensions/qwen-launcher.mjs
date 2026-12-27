import * as path from 'node:path';

const SCRIPT_EXTENSIONS = new Set(['.js', '.mjs', '.cjs']);

function isJavaScriptEntry(value) {
  return SCRIPT_EXTENSIONS.has(path.extname(value).toLowerCase());
}

/**
 * Resolve the current Pi CLI without invoking a shell or relying on a project-local npm shim.
 * An explicit PI_BIN may name a native executable or a JavaScript CLI entrypoint.
 */
export function resolvePiInvocation({ piBin, execPath, argv, existsSync }) {
  if (piBin) {
    const configuredPath = path.resolve(piBin);
    const extension = path.extname(configuredPath).toLowerCase();
    if (extension === '.cmd' || extension === '.bat') {
      throw new Error('PI_BIN must be a native executable or JavaScript entrypoint; .cmd/.bat shims require a shell and are not launched.');
    }
    if (!existsSync(configuredPath)) {
      throw new Error(`PI_BIN does not exist: ${configuredPath}`);
    }
    return isJavaScriptEntry(configuredPath)
      ? { command: execPath, args: [configuredPath] }
      : { command: configuredPath, args: [] };
  }

  const currentEntry = argv[1];
  if (currentEntry && isJavaScriptEntry(currentEntry) && existsSync(currentEntry)) {
    return { command: execPath, args: [currentEntry] };
  }

  const runtimeName = path.basename(execPath).toLowerCase();
  if (runtimeName !== 'node' && runtimeName !== 'node.exe' && existsSync(execPath)) {
    return { command: execPath, args: [] };
  }

  throw new Error('Unable to locate the running Pi CLI. Set PI_BIN to its native executable or JavaScript CLI entrypoint.');
}
