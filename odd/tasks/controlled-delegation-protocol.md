## Controlled Delegation Protocol - Initial Bootstrap
**Stage**: 1 of 2 (analysis-only) | **Date**: 2026-12-14 | **Author**: User-approved first-stage implementation request | **Risk**: item 2 (security) and item 5 (execution environment)

---

## Specs

S1: "Crear o configurar un perfil de subagente Qwen con herramientas exclusivamente de lectura."

S2: "Excluir Bash, PowerShell, Python, edit, write, MCP, Code Mode y cualquier otra herramienta que permita modificar archivos o ejecutar operaciones indirectamente."

S3: "Verificar que el proceso hijo no pueda acceder a herramientas adicionales mediante extensiones."

S4: "Mantener a Luna como responsable de planificación, revisión y autorización."

S5: "Documentar cómo se realizará posteriormente la transición hacia un proceso de implementación restringido."

S6: "No modifiques los archivos de ResearchFlow ni reanudes T5."

S7: "No alteres la configuración global de Gentle Shell sin necesidad."

S8: "Preferí una configuración reversible y específica para los agentes del proyecto."

S9: "Probá las restricciones en un entorno descartable."

S10: "No expongas credenciales ni configuraciones sensibles."

S11: "No consideres que el modo de solo lectura está implementado hasta verificar que Qwen no puede escribir mediante ninguna herramienta disponible."

S12: "Al finalizar, presentame la configuración, los archivos modificados y la evidencia de las pruebas de seguridad."

S13: "No implementes todavía la segunda etapa de escritura autorizada. Primero quiero verificar que la primera funciona correctamente."

---

## Tasks

| ID | Linked Spec | Route | Status | Commit |
|----|-------------|-------|--------|--------|
| T1 | S1-S4, S6-S8, S10 | Configure Qwen profile/model/tool isolation with credential non-exposure | blocked | - |
| T2 | S2-S3, S9-S12 | Tool/extension denial, disposable verification, no completion claim without proof | pending | - |
| T3 | S5, S13 | Documentation of later approval-gated transition only (no stage-2 implementation) | pending | - |

---

## Log

**L1**: Revisé la propuesta y apruebo la arquitectura de Controlled Delegation Protocol.

Quiero que implementes inicialmente la primera etapa: Qwen en modo de análisis y propuesta, sin capacidad de escritura.

Objetivos:

1. Crear o configurar un perfil de subagente Qwen con herramientas exclusivamente de lectura.
2. Excluir Bash, PowerShell, Python, edit, write, MCP, Code Mode y cualquier otra herramienta que permita modificar archivos o ejecutar operaciones indirectamente.
3. Verificar que el proceso hijo no pueda acceder a herramientas adicionales mediante extensiones.
4. Mantener a Luna como responsable de planificación, revisión y autorización.
5. Documentar cómo se realizará posteriormente la transición hacia un proceso de implementación restringido.

Condiciones:

- No modifiques los archivos de ResearchFlow ni reanudes T5.
- No alteres la configuración global de Gentle Shell sin necesidad.
- Preferí una configuración reversible y específica para los agentes del proyecto.
- No expongas credenciales ni configuraciones sensibles.
- Probá las restricciones en un entorno descartable.
- No consideres que el modo de solo lectura está implementado hasta verificar que Qwen no puede escribir mediante ninguna herramienta disponible.

Al finalizar, presentame la configuración, los archivos modificados y la evidencia de las pruebas de seguridad.

No implementes todavía la segunda etapa de escritura autorizada. Primero quiero verificar que la primera funciona correctamente.

**L2**: Implementación T1 iniciada (configuración de perfil Qwen con aislamiento de herramientas y no-exposición de credenciales). Sin writes a fuente/config aún. Trabajo ResearchFlow/T5 permanece pausado.

**L3**: Parent-observed evidence: node --test .pi/tests/qwen-policy.test.mjs reportó 14 passing tests, pero el suite se mantiene mayormente como assertions de texto y su test symlink solo verifica que la función existe. Read-back del código encontró que el launcher aún invoca spawn(process.execPath, ['pi', ...]); el child extension checks inventory antes de registrar sus herramientas custom, así que la allowlist requerida falta en ese punto; el agent profile no se carga por el launcher. T1 incompleta, no hay justificación para claim read-only/security, y T2 no iniciada.

**L4**: T1 blocked pending usable authorized implementation-writer route: repeated gentle-ai-worker code drafts were parent-read and remain nonfunctional (invalid Pi spawn, child tool registration/inventory ordering, and inadequate tests); no active child remains. No read-only/security claim made, T2 not started, old ResearchFlow T5 paused.
