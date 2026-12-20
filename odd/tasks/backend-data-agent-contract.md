# odd/tasks/backend-data-agent-contract.md — Backend ↔ Data Agent contract design (Stage 2)
Risk: none (documentation-only; no behavior/shared code changes)
L1: # Etapa 2 — Definición del contrato Backend ↔ Data Agent [verbatim request start]
La etapa 1 de ResearchFlow está completada y validada. El Backend ya cuenta con persistencia de ResearchJob, invariantes, atomicidad, recuperación y migraciones verificadas contra PostgreSQL real.

Quiero que avances con la etapa 2 del roadmap: definir formalmente el contrato de comunicación entre Backend y Data Agent.

## Objetivo

Diseñar un contrato claro, versionado, robusto y desacoplado que permita al Backend solicitar investigaciones al Data Agent y recibir sus resultados sin compartir estados internos ni generar dependencias innecesarias entre ambos componentes.

## Alcance del análisis

Tené autonomía para investigar el código existente de ambos componentes, identificar sus capacidades reales y determinar qué necesita el contrato.

Considerá especialmente:

- Estructura de las solicitudes y respuestas.
- Identificadores y correlación entre ResearchJob, Attempt y ejecución del Data Agent.
- Estados y ciclo de vida de una solicitud.
- Manejo y clasificación de errores.
- Idempotencia y prevención de ejecuciones duplicadas.
- Timeouts, cancelaciones y límites.
- Versionado y compatibilidad futura.
- Trazabilidad y observabilidad.
- Validación de datos y contratos.
- Recuperación ante fallos de comunicación.

## Criterios arquitectónicos

- El Backend sigue siendo la fuente de verdad del ciclo de vida de los trabajos.
- Data Agent continúa siendo un especialista independiente en investigación.
- No compartir LangGraph state ni estructuras internas entre componentes.
- El contrato debe transmitir datos y resultados, no detalles de implementación.
- Mantener la arquitectura preparada para incorporar un Execution Agent en el futuro.
- Evitar complejidad prematura, abstracciones innecesarias y dependencias adicionales sin justificación.

## Autonomía

Podés explorar, comparar alternativas y proponer la solución que consideres más adecuada.

No necesito instrucciones paso a paso ni que te limite a una implementación predeterminada. Quiero que evalúes la arquitectura existente y tomes decisiones técnicas fundamentadas.

## Entregable de esta etapa

Primero quiero un diseño formal del contrato, documentado en el repositorio, que incluya:

1. Decisiones arquitectónicas y justificación.
2. Esquemas de request y response.
3. Ejemplos concretos de intercambio.
4. Catálogo de estados y errores.
5. Reglas de idempotencia, timeout y recuperación.
6. Estrategia de versionado y compatibilidad.
7. Criterios de aceptación y pruebas necesarias.
8. Riesgos, limitaciones y decisiones pendientes.

No comiences todavía la integración ni modifiques innecesariamente el comportamiento existente. Si detectás que alguna decisión requiere modificar sustancialmente la arquitectura, consultame antes.

Al finalizar, presentame el diseño, las decisiones tomadas, las alternativas descartadas y las dudas que requieran mi intervención.

El objetivo es terminar esta etapa con un contrato técnicamente sólido y listo para implementar.
[verbatim request end]

## Specs
S1: "Diseñar un contrato claro, versionado, robusto y desacoplado que permita al Backend solicitar investigaciones al Data Agent y recibir sus resultados sin compartir estados internos ni generar dependencias innecesarias entre ambos componentes."
S2: "Tené autonomía para investigar el código existente de ambos componentes, identificar sus capacidades reales y determinar qué necesita el contrato."
S3: "Considerá especialmente: - Estructura de las solicitudes y respuestas. - Identificadores y correlación entre ResearchJob, Attempt y ejecución del Data Agent. - Estados y ciclo de vida de una solicitud. - Manejo y clasificación de errores. - Idempotencia y prevención de ejecuciones duplicadas. - Timeouts, cancelaciones y límites. - Versionado y compatibilidad futura. - Trazabilidad y observabilidad. - Validación de datos y contratos. - Recuperación ante fallos de comunicación."
S4: "El Backend sigue siendo la fuente de verdad del ciclo de vida de los trabajos."
S5: "Data Agent continúa siendo un especialista independiente en investigación."
S6: "No compartir LangGraph state ni estructuras internas entre componentes."
S7: "El contrato debe transmitir datos y resultados, no detalles de implementación."
S8: "Mantener la arquitectura preparada para incorporar un Execution Agent en el futuro."
S9: "Evitar complejidad prematura, abstracciones innecesarias y dependencias adicionales sin justificación."
S10: "Podés explorar, comparar alternativas y proponer la solución que consideres más adecuada."
S11: "No necesito instrucciones paso a paso ni que te limite a una implementación predeterminada. Quiero que evalúes la arquitectura existente y tomes decisiones técnicas fundamentadas."
S12: "Primero quiero un diseño formal del contrato, documentado en el repositorio, que incluya: 1. Decisiones arquitectónicas y justificación. 2. Esquemas de request y response. 3. Ejemplos concretos de intercambio. 4. Catálogo de estados y errores. 5. Reglas de idempotencia, timeout y recuperación. 6. Estrategia de versionado y compatibilidad. 7. Criterios de aceptación y pruebas necesarias. 8. Riesgos, limitaciones y decisiones pendientes."
S13: "No comiences todavía la integración ni modifiques innecesariamente el comportamiento existente. Si detectás que alguna decisión requiere modificar sustancialmente la arquitectura, consultame antes."
S14: "Al finalizar, presentame el diseño, las decisiones tomadas, las alternativas descartadas y las dudas que requieran mi intervención."
S15: "El objetivo es terminar esta etapa con un contrato técnicamente sólido y listo para implementar."

## Tasks
T1 | S1-5,7-11 | architecture-exploration/evidence-collection | done | not planned — documentation-only task
T2 | S1-4,6,8-15 | design/contract-document | done | not planned — documentation-only task
T3 | all | independent-parent-spot-check/close | done | not planned — documentation-only task

## Log
[Log section reserved for temporal entries]
• L2 (timeline): User selected UI option `HTTP asíncrono durable (recomendado)` as the design basis; integration implementation remains unauthorized.
• L3 (proposal documented): The proposed async durable HTTP contract was documented at `docs/project/backend-data-agent-contract.md`; user selected the design basis but did not authorize integration; parent read-back verified nine JSON examples parse, no stale contract leakage/deadline tokens, and design claims are bounded to existing code evidence; no implementation/tests/config/migrations/commits were performed.
• L4 (T3 closure): Verified contract at `docs/project/backend-data-agent-contract.md`; no integration implemented; 9 fenced JSON blocks parsed via `json.loads` (9 valid, 0 invalid); grep confirmed no stale `protocol_status`, `deadline_seconds`, `deadline_iso`, internal-ID wording, false date/version metadata, or 204 response; examples carry job_id/attempt_id/execution_id as expected; design stays authorization-only; verified against existing code evidence for contract claims; no code/tests/config/migrations/commits were performed.
• L5 (design-doc approval): User selected `Aprobar como base de v1.0` for five recommendation domains (Auth, Persistence/restart, Retention, Limits, Time); design doc updated with `v1.0 design decisions approved; implementation separately unauthorized` status line and compact Approved Decision Record documenting decisions/alternatives/tradeoffs/risks/dependencies per domain; seven "Risks & Open Decisions" replaced with `Implementation Validation Gates`; error codes include `410 EXECUTION_RESULT_EXPIRED`. L1-L4 preserved, T1-T3 done. No source edits; authorization-only.
• L6 (reconciliation): User selected `Aprobar como base de v1.0` confirmed; design doc reconciled: title to "v1.0 Approved Design"; status explicitly authorization-only without contradictory wording; deadline limits explicit in Recovery Rules; transaction commit before 202 + lease/checkpoint recovery + exactly-once caveat added; polling values updated to 1,2,4,8,15s cap ±20% jitter with Retry-After cap 30s; AC13 covers both byte limits; AC15-AC17 added for restart/recovery, 7-day expiry/tombstone/410, and service auth. No code/tests/config/migrations/commits changed.
• L7 (final corrections): Parent spot-check gaps addressed: HTTP Interface GET now includes `410 Gone` for EXECUTION_RESULT_EXPIRED; new Normative Contract Requirements section added with explicit Authentication/Payload Limits/Timing control-plane details; AC13 updated to remove "documented without hardcoded default" wording; Out-of-Scope section revised to clarify approved design recorded only, implementation separately unauthorized. No code/tests/config/migrations/commits performed.
• L8 (header contract): POST now explicitly requires `Idempotency-Key` header in normative section; Backend reuses identical key across retries with same semantic body and execution_id; Data Agent returns existing resource for exact replay, 409 for changed semantic body under same key. No code/tests/config/migrations/commits performed.
