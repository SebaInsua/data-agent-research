#!/usr/bin/env python3
"""ResearchFlow isolated testing environment launcher.

This launcher injects validated DSN environment variables into subprocesses
without reading/writing .env files or modifying global configurations.

Usage:
    python run_isolated_tests.py -- <command> [args...]

Requirements (must be set in parent environment):
- DATA_AGENT_TEST_DATABASE_URL=<valid PostgreSQL DSN>

APP_ENV=testing is injected into child process only (not required from parent).

DSN validation before launch:
- host must be 127.0.0.1
- port must be 5433 (port 5432 rejected)
- dbname must be test_research

On validation failure, exits with code 1 without printing credentials.
"""

import os
import subprocess
import sys
from pathlib import Path


def validate_dsn_for_launch() -> str:
    """Validate DSN from environment before launch.

    Parent only needs DATA_AGENT_TEST_DATABASE_URL. APP_ENV can be missing
    (will be set in child process).

    Returns:
        Validated DSN string if all checks pass

    Raises:
        RuntimeError: If validation fails (no secrets in error)
        SystemExit: On any failure (clean exit, no credentials exposed)
    """
    # Only require DATA_AGENT_TEST_DATABASE_URL from parent
    test_dsn = os.getenv("DATA_AGENT_TEST_DATABASE_URL")
    if not test_dsn:
        print(
            "Error: DATA_AGENT_TEST_DATABASE_URL must be set in parent environment",
            file=sys.stderr
        )
        sys.exit(1)

    # Import and use strict validation from persistence module
    try:
        agent_dir = str(Path(__file__).parent.parent)
        if agent_dir not in sys.path:
            sys.path.insert(0, agent_dir)
        from app.services.persistence import validate_test_dsn
        parsed = validate_test_dsn(test_dsn)

        # Additional sanity check - don't leak anything in output
        _ = parsed.get("host"), parsed.get("port"), parsed.get("dbname")
    except ImportError:
        print(
            "Error: Unable to load validation module",
            file=sys.stderr
        )
        sys.exit(1)
    except RuntimeError as e:
        error_msg = str(e).lower()
        if "invalid database configuration" in error_msg:
            print(
                "Error: DSN validation failed - host/port/db must match "
                "127.0.0.1:5433/test_research",
                file=sys.stderr
            )
        else:
            print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    return test_dsn


def main(argv=None):
    """Launcher main entry point.

    Args:
        argv: Command line arguments (defaults to sys.argv[1:])
    """
    if argv is None:
        # Find -- separator position
        try:
            sep_idx = sys.argv.index("--")
            argv = sys.argv[sep_idx + 1:]
        except (ValueError, AttributeError):
            print(
                "Usage: run_isolated_tests.py -- <command> [args...]",
                file=sys.stderr
            )
            sys.exit(1)

    if not argv:
        print("Error: No command provided after '--'", file=sys.stderr)
        sys.exit(1)

    # Validate DSN before spawning subprocess
    dsn = validate_dsn_for_launch()

    # Prepare child environment with injected vars (no .env files touched)
    child_env = os.environ.copy()

    # Remove inherited TEST_DATABASE_URL and PG* variables to prevent bypass attacks
    for key in list(child_env.keys()):
        if key == 'TEST_DATABASE_URL' or (key.upper().startswith('PG') and len(key) >= 2):
            child_env.pop(key, None)

    # Inject required env vars for child process
    child_env["APP_ENV"] = "testing"
    child_env["DATA_AGENT_TEST_DATABASE_URL"] = dsn
    child_env["DATABASE_URL"] = dsn

    # Execute command with validated environment
    try:
        result = subprocess.run(argv, env=child_env)
        sys.exit(result.returncode)
    except FileNotFoundError as e:
        print(f"Error: Command not found: {e.filename}", file=sys.stderr)
        sys.exit(127)


if __name__ == "__main__":
    main()
