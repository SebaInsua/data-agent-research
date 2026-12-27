"""Product chat orchestration (T5/T6 of ui-research-product-tabs).

Answers a question about a job's current product artifact and, when the user asks
for a change, applies it: the model is instructed to output the COMPLETE revised
artifact JSON inside a fenced ```json block; the block is validated against the
executor artifact shape (the shape ``assemble_product`` produces: spec, content,
metadata, provenance, warnings, errors) and, when valid, persisted as a NEW
immutable ``executor_artifact_versions`` row (version = current + 1) with the job
pointer advanced. The job status is left untouched (D2: gate-2 re-approval is
deferred in v1, so an approved job stays approved).

Message persistence is deliberately NOT done here (D3 revised): the product chat
keeps its messages client-side in v1, so each turn is an independent, ephemeral
graph invocation (no conversation rows, no shared checkpointer thread).

Honesty: an invalid JSON block, a shape violation, or an artifact too large for
the context budget yields ``changed=False`` with an explanatory reply - never a
fabricated or corrupted artifact. Only a DB failure while persisting an already
validated artifact surfaces as an error (the route maps it to 500).
"""

from __future__ import annotations

import json
import logging
from uuid import uuid4

from langchain_core.messages import HumanMessage

from app.repositories.executor_job_repository import (
    create_executor_artifact_version,
    get_latest_executor_job_attempt,
    update_executor_job_current_version,
)
from app.services.executor_job_service import (
    _REPORT_SCHEMA_VERSION,
    _canonical_digest,
    _derive_report_status,
)

logger = logging.getLogger(__name__)

# Upper bound for the user's chat message (characters, after stripping).
MAX_PRODUCT_CHAT_MESSAGE_CHARS = 4000

# Character budget for the serialized current artifact included in the context
# prompt. When the artifact exceeds it, the prompt degrades to summary + section
# list and changes are refused honestly (applying a change reconstructed from
# truncated context would corrupt stored content). The budget keeps the whole
# prompt well under the graph context limit (MAX_CONTEXT_TOKENS = 12000).
MAX_ARTIFACT_CONTEXT_CHARS = 24000

# Per-section body truncation when the artifact is too large for full fidelity.
_TRUNCATED_BODY_CHARS = 500

# The six keys of the executor artifact shape produced by the Agent's
# ``assemble_product`` and consumed by ``product_builder``.
_ARTIFACT_KEYS = ("spec", "content", "metadata", "provenance", "warnings", "errors")

_CHANGE_REFUSED_REPLY = (
    "No se pudo aplicar el cambio al producto: la respuesta del modelo no contenía "
    "un JSON de artefacto válido y completo, así que no se guardó ninguna nueva "
    "versión. Podés volver a pedir el cambio."
)
_CHANGE_TOO_LARGE_REPLY = (
    "No se pudo aplicar el cambio al producto: el producto actual supera el límite "
    "de contexto del chat, así que no se guardó ninguna nueva versión para no "
    "corromper su contenido."
)

_CHANGE_INSTRUCTIONS = (
    "Instrucciones:\n"
    "- Respondé las preguntas del usuario sobre este producto usando la información "
    "del artefacto.\n"
    "- Si el usuario pide un cambio (por ejemplo modificar, agregar o quitar una "
    "sección), devolvé el artefacto COMPLETO revisado como un único objeto JSON "
    "dentro de un bloque cercado con ```json y nada de texto adicional dentro del "
    "bloque. El bloque debe incluir las seis claves del artefacto: spec, content, "
    "metadata, provenance, warnings y errors, con todo el contenido (no lo omitas "
    "ni lo resumas).\n"
    "- Si el usuario solo pregunta, respondé con texto normal (sin bloque ```json)."
)


def build_product_chat_prompt(product: dict, user_message: str) -> str:
    """Build the single context prompt sent to the agent for one product-chat turn.

    Always contains: the artifact summary (spec highlights + metadata), the
    section list, the change instructions, and the user's message. When the
    serialized artifact fits the context budget it is embedded in full so the
    model can reproduce a COMPLETE revised artifact faithfully; otherwise each
    section body is truncated and the prompt states that changes cannot be
    applied in that mode.
    """
    spec = product.get("spec") or {}
    sections = product.get("content") or []
    metadata = product.get("metadata") or {}
    warnings = product.get("warnings") or []
    errors = product.get("errors") or []

    summary_lines = [
        f"Título: {spec.get('title') or '(sin título)'}",
        f"Tipo de producto: {spec.get('product_type') or '(sin especificar)'}",
        f"Formato: {spec.get('format') or '(sin especificar)'}",
        f"Primera versión: {spec.get('first_version') or '(sin especificar)'}",
        f"Audiencia: {spec.get('audience') or '(sin especificar)'}",
        f"Propuesta de valor: {spec.get('value_prop') or '(sin especificar)'}",
    ]
    if metadata:
        summary_lines.append(f"Metadata: {json.dumps(metadata, ensure_ascii=False)}")
    if warnings:
        summary_lines.append("Warnings del producto: " + "; ".join(str(w) for w in warnings))
    if errors:
        summary_lines.append("Errors del producto: " + "; ".join(str(e) for e in errors))

    section_lines = [
        f"{index}. {section.get('title') or '(sin título)'}"
        for index, section in enumerate(sections, start=1)
    ]

    serialized = json.dumps(product, ensure_ascii=False)
    if len(serialized) <= MAX_ARTIFACT_CONTEXT_CHARS:
        artifact_block = (
            "## Artefacto actual (JSON completo)\n" + serialized
        )
    else:
        # Too large for full fidelity: summary + truncated section list, and an
        # explicit note that changes cannot be applied from truncated context.
        truncated_sections = []
        for index, section in enumerate(sections, start=1):
            body = str(section.get("body") or "")
            if len(body) > _TRUNCATED_BODY_CHARS:
                body = body[:_TRUNCATED_BODY_CHARS] + " [...] (truncado)"
            truncated_sections.append(
                f"{index}. {section.get('title') or '(sin título)'}\n{body}"
            )
        artifact_block = (
            "## Artefacto actual (resumen; contenido truncado por límite de contexto)\n"
            "El producto es demasiado extenso para incluirse completo en este chat, "
            "así que NO se pueden aplicar cambios sobre él en este modo; respondé "
            "solo preguntas.\n\nSecciones:\n" + "\n".join(truncated_sections)
        )

    return (
        "## Producto actual\n" + "\n".join(summary_lines) + "\n\n"
        + (
            "## Secciones\n" + "\n".join(section_lines) + "\n\n"
            if section_lines else ""
        )
        + artifact_block + "\n\n"
        + _CHANGE_INSTRUCTIONS + "\n\n"
        + "## Mensaje del usuario\n" + user_message
    )


def validate_product_payload(payload) -> bool:
    """Validate a proposed artifact against the executor artifact shape.

    Mirrors what the Agent's ``assemble_product`` produces and what
    ``product_builder`` / the artifact repository expect: a non-empty object with
    ``spec`` (non-empty dict), ``content`` (list of section objects with string
    ``body``), ``metadata`` (dict), ``provenance`` (dict), ``warnings`` and
    ``errors`` (lists of strings). All six keys must be present.
    """
    if not isinstance(payload, dict):
        return False
    if any(key not in payload for key in _ARTIFACT_KEYS):
        return False

    spec = payload["spec"]
    if not isinstance(spec, dict) or not spec:
        return False

    content = payload["content"]
    if not isinstance(content, list) or not content:
        return False
    for section in content:
        if not isinstance(section, dict):
            return False
        if not isinstance(section.get("body"), str):
            return False
        if "title" in section and not isinstance(section["title"], str):
            return False

    if not isinstance(payload["metadata"], dict):
        return False
    if not isinstance(payload["provenance"], dict):
        return False
    for key in ("warnings", "errors"):
        values = payload[key]
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            return False

    return True


def extract_change_block(reply: str) -> tuple[str, object]:
    """Extract the fenced ```json block from a model reply.

    Returns ``(status, data)`` with ``status`` one of:
    - ``"none"``: no fenced JSON block (a plain answer / reply-only turn);
    - ``"invalid"``: a block was present but is not a JSON object, or is not valid
      JSON;
    - ``"valid"``: a fenced block parsed into a JSON value (shape validation is
      done separately by ``validate_product_payload``).

    The last fenced ```json block wins (the model may narrate before the block).
    """
    text = reply or ""
    lowered = text.lower()
    start = lowered.rfind("```json")
    if start == -1:
        return "none", None

    body_start = start + len("```json")
    end = lowered.find("```", body_start)
    if end == -1:
        return "invalid", None

    raw = text[body_start:end].strip()
    if not raw:
        return "invalid", None
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return "invalid", None
    if not isinstance(data, dict):
        return "invalid", None
    return "valid", data


def send_product_message(db_pool, graph, job: dict, artifact: dict, user_message: str) -> dict:
    """Run one product-chat turn: ask the agent, apply a valid change if proposed.

    Returns ``{"reply": str, "changed": bool, "version": int}``. Raises on graph
    failure or on a DB failure while persisting an already validated artifact
    (the route maps those to 500); honest "change could not be applied" outcomes
    are reported as ``changed=False`` with an explanatory reply.

    Messages are NOT persisted (D3 revised: client-side in v1); the graph runs on
    an ephemeral per-request thread so no conversation state is shared.
    """
    product = artifact.get("product_jsonb")
    if isinstance(product, str):
        product = json.loads(product)
    product = product or {}
    current_version = artifact.get("version") or job.get("current_version") or 0

    prompt = build_product_chat_prompt(product, user_message)
    initial_state = {
        "messages": [HumanMessage(content=prompt)],
        "iteration": 0,
        "response": "",
        "history": [],
    }
    config = {
        "recursion_limit": 25,
        "configurable": {"thread_id": f"product-chat-{job['id']}-{uuid4()}"},
    }
    result = graph.invoke(initial_state, config=config)
    reply = result.get("response") or ""

    status, proposed = extract_change_block(reply)

    if status == "none":
        return {"reply": reply, "changed": False, "version": current_version}

    if status == "invalid" or not validate_product_payload(proposed):
        logger.info(
            "Product chat change for job %s rejected: invalid JSON or shape", job["id"]
        )
        return {"reply": _CHANGE_REFUSED_REPLY, "changed": False, "version": current_version}

    # Too-large artifacts were prompted in summary-only mode: refuse honestly
    # rather than storing an artifact reconstructed from truncated context.
    if len(json.dumps(product, ensure_ascii=False)) > MAX_ARTIFACT_CONTEXT_CHARS:
        logger.info("Product chat change for job %s refused: artifact too large", job["id"])
        return {"reply": _CHANGE_TOO_LARGE_REPLY, "changed": False, "version": current_version}

    attempt = get_latest_executor_job_attempt(db_pool, job["id"])
    if attempt is None:
        # Defensive: an artifact exists (loaded above) but its attempt vanished.
        raise RuntimeError(f"No attempt found for job {job['id']} while persisting a product change.")

    new_version = current_version + 1
    content_digest = _canonical_digest(proposed)
    report_status = _derive_report_status(proposed)

    inserted = create_executor_artifact_version(
        pool=db_pool,
        artifact_id=uuid4(),
        job_id=job["id"],
        attempt_id=attempt["id"],
        version=new_version,
        schema_version=_REPORT_SCHEMA_VERSION,
        report_status=report_status,
        product_jsonb=proposed,
        content_digest=content_digest,
    )
    if inserted is None:
        raise RuntimeError(
            f"Artifact insert for job {job['id']} returned no row (version {new_version})."
        )

    if not update_executor_job_current_version(db_pool, job["id"], new_version):
        raise RuntimeError(
            f"Job pointer update for job {job['id']} failed (version {new_version})."
        )

    logger.info(
        "Product chat change applied for job %s: version %s -> %s",
        job["id"], current_version, new_version,
    )
    return {"reply": reply, "changed": True, "version": new_version}