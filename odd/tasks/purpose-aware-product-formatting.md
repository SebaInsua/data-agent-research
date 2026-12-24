# Purpose-aware product formatting

Estado: **Autorizado** (usuario, 2026-12-24, verbatim en L2). Captura de propuesta 2026-12-23.

## Specs

- **S1** — Captura de propuesta (2026-12-23; el mensaje original no está disponible, la propuesta lo registra): el ejecutor genera el producto **sin adaptar el formato a su uso/finalidad**. El `product_planner` determina la finalidad/uso (enseñar / consultar / practicar / inspirar…) y la mapea a **elementos de formato**: ejercicios, ejemplos prácticos, pasos guiados, checklists, tablas de referencia, glosario. El `content_generator` genera esos elementos cuando el plan los pide.
- **S2** — Usuario (2026-12-24, verbatim): «Quiero que implementes el 1 idea 1, 2 completo y 3 completo» → autoriza la feature completa.

## Design decisions (resueltas al autorizar)

- **Finalidad**: el planner infiere `purpose` del brief/research: `teach | consult | practice | inspire | other`; si el brief trae una finalidad explícita (campo opcional), gana. El spec lleva `purpose` como campo nuevo junto a `product_type` (`_derive_spec`, `agent/app/nodes/executor/product_planner.py:90`).
- **Mapeo**: guía fija finalidad → elementos candidatos, con discreción del LLM para agregar/quitar por producto (el planner ya es un nodo LLM: `_propose_outline:138`; sin llamada extra).
- **Plan**: el planner emite `format_elements` (lista `{type, topic}`) en el plan.
- **Generación**: `content_generator` recibe instrucciones por elemento pedido (`_draft_section_prompt:63`); cada elemento planificado se renderiza como bloque de contenido. Hoy el generador no tiene ninguna conciencia de formato — esto se la agrega.
- **PDF**: el render no cambia (más bloques de contenido por el pipeline existente).

## Where things live (grounding, explorer 2026-12-24)

- `agent/app/nodes/executor/product_planner.py` — `_derive_spec:90`, `product_type:96` / `_derive_product_type:11`, `_propose_outline:138`.
- `agent/app/nodes/executor/content_generator.py` — `_draft_section_prompt:63`, `_sanitize_body:32`; hoy lee solo title/audience/recipe-count.
- Finalidad desde brief/research: `agent/app/services/research/executor_brief.py:127,219`.
- Render PDF (backend) sin cambios.

## Tasks

- **T1** (S1, S2) — *Planner*: infiere `purpose` y emite `format_elements` según la finalidad (guía fija + discreción LLM); tests en `agent/tests/test_executor_product_planner.py`. Route: agent. Commit: `6280f62` *(comparte `product_planner.py` con T10 de product-visual-media → mismo worker, secuencial dentro de la corrida; T10 preservado verbatim)*
- **T2** (S1, S2) — *content_generator*: genera los elementos de formato planificados; tests en `agent/tests/test_executor_content_generator.py`. Route: agent. Commit: `6280f62` (misma unidad: T1+T2 son un solo comportamiento end-to-end de la feature)

## Log

- **L1** (2026-12-23): captura de propuesta (mensaje original no disponible; la propuesta registra el problema y la idea — ver historial git de este archivo).
- **L2** (usuario, 2026-12-24, verbatim): «Quiero que implementes el 1 idea 1, 2 completo y 3 completo» → feature completa autorizada.