"""S5 (odd/tasks/executor-quality-wave-2.md): shared retry/backoff helper.

The executor hardcoded its own retry loop for draft and proofread; ``retry_with_backoff``
extracts that pattern into one reusable helper so research can adopt it later (touching
trailsearch_adapter is out of scope for this wave). The policy is preserved exactly:
ServiceUnavailableError (transient) retries with exponential backoff, any other exception
is deterministic and returns immediately, and exhausted transient attempts report the
last error.
"""

from app.core.exceptions import ServiceUnavailableError
from app.services.backoff import (
    KIND_DETERMINISTIC,
    KIND_TRANSIENT,
    retry_with_backoff,
)


def test_success_on_first_attempt_without_sleep():
    sleeps = []
    ok, value, error, kind = retry_with_backoff(
        lambda: "resultado", attempts=3, backoff_base=1.0, sleep=sleeps.append
    )
    assert ok is True
    assert value == "resultado"
    assert error is None
    assert kind is None
    assert sleeps == []


def test_transient_error_retries_with_exponential_backoff():
    """El backoff crece exponentialmente: el intento n duerme base * 2**(n-1)."""
    sleeps = []
    calls = {"count": 0}

    def flaky():
        calls["count"] += 1
        if calls["count"] < 3:
            raise ServiceUnavailableError("timeout transitorio")
        return "recuperado"

    ok, value, error, kind = retry_with_backoff(
        flaky, attempts=3, backoff_base=2.0, sleep=sleeps.append
    )
    assert ok is True
    assert value == "recuperado"
    assert error is None
    assert kind is None
    assert sleeps == [2.0, 4.0]
    assert calls["count"] == 3


def test_transient_exhaustion_reports_last_error_with_transient_kind():
    sleeps = []
    calls = {"count": 0}

    def always_fails():
        calls["count"] += 1
        raise ServiceUnavailableError(f"fallo {calls['count']}")

    ok, value, error, kind = retry_with_backoff(
        always_fails, attempts=3, backoff_base=1.0, sleep=sleeps.append
    )
    assert ok is False
    assert value is None
    assert kind == KIND_TRANSIENT
    assert error == "fallo 3"
    assert calls["count"] == 3
    # Sin sleep despues del ultimo intento agotado.
    assert sleeps == [1.0, 2.0]


def test_deterministic_error_returns_immediately_without_retry():
    """Cualquier excepcion no-transitoria es determinista: retry no ayuda, se devuelve
    al instante con su tipo y detalle (misma forma que los errores de seccion del
    ejecutor) y no consume los intentos restantes ni duerme."""
    sleeps = []
    calls = {"count": 0}

    def broken():
        calls["count"] += 1
        raise ValueError("respuesta ilegible")

    ok, value, error, kind = retry_with_backoff(
        broken, attempts=3, backoff_base=1.0, sleep=sleeps.append
    )
    assert ok is False
    assert value is None
    assert kind == KIND_DETERMINISTIC
    assert error == "ValueError: respuesta ilegible"
    assert calls["count"] == 1
    assert sleeps == []


def test_attempts_is_clamped_to_at_least_one():
    calls = {"count": 0}

    def failing():
        calls["count"] += 1
        raise ServiceUnavailableError("down")

    ok, _value, error, kind = retry_with_backoff(
        failing, attempts=0, backoff_base=1.0, sleep=lambda _s: None
    )
    assert ok is False
    assert kind == KIND_TRANSIENT
    assert error == "down"
    assert calls["count"] == 1


def test_custom_transient_errors_tuple_is_respected():
    """El helper es generico: la clase transitoria es configurable (research puede
    registrar sus propios errores de proveedor); lo no-transitorio sigue siendo
    determinista e inmediato."""

    class ProviderOutage(Exception):
        pass

    calls = {"count": 0}

    def sometimes():
        calls["count"] += 1
        if calls["count"] < 2:
            raise ProviderOutage("outage")
        return "ok"

    ok, value, _error, _kind = retry_with_backoff(
        sometimes,
        attempts=2,
        backoff_base=0.0,
        transient_errors=(ProviderOutage,),
        sleep=lambda _s: None,
    )
    assert ok is True
    assert value == "ok"
    assert calls["count"] == 2

    # Un ValueError con un custom tuple sigue siendo determinista (1 intento, imediato).
    def broken():
        raise ValueError("boom")

    ok, _value, error, kind = retry_with_backoff(
        broken,
        attempts=3,
        backoff_base=0.0,
        transient_errors=(ProviderOutage,),
        sleep=lambda _s: None,
    )
    assert ok is False
    assert kind == KIND_DETERMINISTIC
    assert error == "ValueError: boom"


def test_service_unavailable_is_transient_by_default():
    """PRESERVE: la clase transitoria por default es ServiceUnavailableError (el cliente
    LLM del ejecutor envuelve timeouts/conexiones/respuestas malformadas en ella)."""
    calls = {"count": 0}

    def flaky():
        calls["count"] += 1
        if calls["count"] < 2:
            raise ServiceUnavailableError("El servicio de IA no está disponible.")
        return "ok"

    ok, value, _error, _kind = retry_with_backoff(
        flaky, attempts=2, backoff_base=0.0, sleep=lambda _s: None
    )
    assert ok is True
    assert value == "ok"