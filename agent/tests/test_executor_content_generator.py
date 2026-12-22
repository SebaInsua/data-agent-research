import threading
import time

from app.nodes.executor import content_generator as cg


def test_content_generator_drafts_sections_concurrently(monkeypatch):
    """A+B: las secciones se redactan en paralelo (no en serie) preservando el orden del outline."""
    lock = threading.Lock()
    inflight = {"current": 0, "max": 0}

    def fake_call(messages, response_format=None):
        with lock:
            inflight["current"] += 1
            inflight["max"] = max(inflight["max"], inflight["current"])
        time.sleep(0.05)
        with lock:
            inflight["current"] -= 1
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", fake_call)

    outline = [f"capitulo {i}" for i in range(4)]
    result = cg.content_generator({"spec": {"outline": outline, "title": "t", "audience": "a"}})

    assert len(result["sections"]) == 4
    assert result["errors"] == []
    assert [s["title"] for s in result["sections"]] == outline
    # En serie el max seria 1; en paralelo debe ser > 1.
    assert inflight["max"] > 1