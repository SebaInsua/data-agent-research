"""Shared retry/backoff helper for executor LLM calls (S5).

odd/tasks/executor-quality-wave-2.md, S5: the executor hardcoded its own retry loop
for draft and proofread; this module extracts that pattern into one reusable helper so
research can adopt it later (touching trailsearch_adapter is out of scope for this wave).

The policy mirrors the executor's existing behavior exactly (preserved by the refactor):

- Transient errors (``ServiceUnavailableError`` by default: the executor LLM client wraps
  timeouts, connection errors and malformed responses into it) are retried with
  exponential backoff — attempt ``n`` sleeps ``backoff_base * 2**(n-1)`` seconds.
- Any other exception is deterministic (parse/JSON errors, client bugs): retrying cannot
  help, so it is returned immediately without consuming the remaining attempts.
- After all transient attempts are exhausted the failure is reported with the last
  transient exception's message.
"""

import time

from app.core.exceptions import ServiceUnavailableError

#: Outcome kinds returned by ``retry_with_backoff``.
KIND_TRANSIENT = "transient"          # every attempt failed with a transient error
KIND_DETERMINISTIC = "deterministic"  # non-transient exception: immediate, no retry

#: Default transient error class for LLM calls.
DEFAULT_TRANSIENT_ERRORS = (ServiceUnavailableError,)


def retry_with_backoff(
    operation,
    *,
    attempts=1,
    backoff_base=0.0,
    transient_errors=DEFAULT_TRANSIENT_ERRORS,
    sleep=None,
):
    """Run ``operation`` with exponential backoff on transient errors.

    Returns ``(ok, value, error, kind)``:

    - ``ok`` True: ``value`` is the operation's return value; ``error``/``kind`` None.
    - ``ok`` False, ``kind`` KIND_TRANSIENT: every attempt raised a transient error;
      ``error`` is ``str`` of the last one (the backoff delays were already applied
      between attempts, none after the last one).
    - ``ok`` False, ``kind`` KIND_DETERMINISTIC: a non-transient exception escaped;
      ``error`` is ``f"{type(exc).__name__}: {exc}"`` — the honest detail shape the
      executor records for section errors. No backoff applies to it.

    ``attempts`` is clamped to at least 1; ``operation`` runs at most that many times.
    ``sleep`` is injectable for tests (defaults to ``time.sleep``). ``transient_errors``
    is a tuple of exception classes treated as retryable (generic: research can register
    its own provider-outage classes).
    """
    sleeper = sleep if sleep is not None else time.sleep
    attempts = max(1, attempts)
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            return (True, operation(), None, None)
        except transient_errors as exc:
            last_error = str(exc)
            if attempt < attempts:
                sleeper(backoff_base * (2 ** (attempt - 1)))
        except Exception as exc:
            return (False, None, f"{type(exc).__name__}: {exc}", KIND_DETERMINISTIC)
    return (False, None, last_error, KIND_TRANSIENT)