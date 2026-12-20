# Luna–Hermes Coordination Policy

Feature scope: Add parent-coordinator instructions and enforceable Hermes task-attempt/output-path controls. Preserve Pi Subagents and `/qwen-analysis`; no commits or integration.

## Specs

S1: “Incorporá las reglas generales de coordinación en `assets/orchestrator.md`.”

S2: “Incorporá el procedimiento detallado de delegación, paquete de tareas, límite de intentos y revisión en `assets/orchestrator-delegation.md`.”

S3: “Regenerá la tarjeta de delegación completa utilizando el mecanismo oficial del proyecto.”

S4: “Verificá que las instrucciones específicas de Luna no se filtren a los subagentes.”

S5: “Cada tarea debe tener un identificador único.”

S6: “Si falla, Luna debe diagnosticar el problema y proporcionar una corrección concreta antes del segundo intento.”

S7: “El segundo intento debe quedar vinculado a ese diagnóstico.”

S8: “Si vuelve a fallar, bloquear nuevos intentos equivalentes.”

S9: “Solo se puede iniciar otro ciclo con una tarea nueva que declare una hipótesis diferente y un alcance revisado.”

S10: “Qwen ejecuta las instrucciones, no decide arquitectura ni amplía el alcance.”

S11: “Implementá una lista explícita de rutas permitidas, independiente de `includePaths`.”

S12: “Validar todos los archivos modificados cuando se recibe el resultado.”

S13: “Rechazar cualquier archivo fuera del alcance autorizado.”

S14: “Volver a validar las rutas al aplicar los cambios, antes de realizar cualquier escritura.”

S15: “Mantener la protección del manifiesto, los hashes y la confirmación humana existentes.”

S16: “Agregar pruebas para:
- Primer intento permitido.
- Segundo intento permitido únicamente con diagnóstico y corrección de Luna.
- Tercer intento equivalente rechazado.
- Nueva tarea con hipótesis y alcance revisados.
- Rechazo de archivos fuera de las rutas permitidas.
- Revalidación de rutas durante la aplicación.
- Preservación de la confirmación humana y del manifiesto aprobado.
- Ausencia de instrucciones de Luna en el contexto de los subagentes.”

S17: “No modificar `gentle-agents.ts` ni `agents-runner.ts`.”

S18: “No modificar `/qwen-analysis`.”

S19: “No modificar `model-router`.”

S20: “No editar copias instaladas bajo `node_modules`.”

S21: “No tocar las 168 entradas ajenas al alcance que ya existen en el workspace.”

S22: “No realizar commits, merges ni integraciones automáticas.”

S23: “No debilitar ningún control de seguridad existente.”

## Tasks

| ID | Linked Specs | Route | Status | Commit |
|----|--------------|-------|--------|--------|
| T1 | S1-S4, S16, S17-S20 | Gentle Pi source assets; regenerate card and verify primary/child prompt separation | blocked: correct source checkout path not provided; user paused this branch after authorized path was not Gentle Pi | none |
| T2 | S5-S10, S16, S23 | Implement Hermes task identity, two-attempt gate, explicit Luna review disposition bound to run/diff/manifest, diagnosis binding, revised-task protocol, and worker-only task packet across `.pi/extensions/hermes-worker/{index.ts,core.mjs,runtime.mjs}` with focused tests | done: 14/14 tests; syntax and scoped diff checks pass; independent verifier reports S5-S10/S16/S23 met | none |

| T3 | S11-S15, S16, S23 | Add explicit allowed-output paths and validate at result capture and immediately before apply writes; focused tests | done: full Hermes suite passed 14/14; scoped diff check passes; independent verifier reports S11-S16/S23 met | none |
| T4 | S4, S16-S23 | Run complete Hermes and prompt-closure checks; independent security review; report exact status | blocked: Hermes tests and independent review complete; Gentle Pi prompt/card closure awaits correct source checkout path (T1) | none |

Risk: item 2 (security) and item 3 (scope/contract enforcement).

## Log

L1: Vamos a implementar el plan definitivo de coordinación entre Luna, Pi Subagents y Hermes Worker que acabamos de validar.

L2: Design decision: require a distinct `hermes_review_result` tool call after every run. A run is not retryable until Luna records `correction_required` with diagnosis and concrete correction, and `hermes_apply` is available only after Luna records `accepted`; the existing interactive human confirmation remains mandatory. This creates a code-verifiable review transition instead of trusting attempt fields alone.

L3: Test-first RED for T3 observed: `node --test .pi/extensions/hermes-worker/core.test.mjs` produced 9 passes and 4 failures. Failures identified missing allowlist digest/validation and legacy fixture expectations out of sync. After implementation and expectation updates, the focused Hermes suite passed 13/13. The allowlist is separate from input includePaths, included in the apply manifest, checked on returned snapshot paths, and revalidated during apply.

L4: T3 complete; T2 resumed for final review-gate/task-prompt wiring verification before the combined suite. Existing apply/hash/TOCTOU checks remain covered by the 13 passing focused tests.

L5: Combined Hermes suite now passes 14/14; `node --check` for core/runtime and `node --check --experimental-strip-types` for index.ts pass. Repository-wide `git diff --check` exits 2 due trailing whitespace in unrelated existing agent/frontend files; those files are outside scope and remain untouched. Run the scoped diff check before closing local tasks.

L6: Parent review found an escaped-regex bug in ledger whitespace normalization and a weak equivalent-task assertion; added a newline-equivalence regression, observed RED, corrected normalization, and reran the full suite GREEN (14/14). Scoped `git diff --check -- .pi/extensions/hermes-worker odd/tasks/luna-hermes-coordination.md` passes. Independent `gentle-ai-verify` reviewed S5-S16/S23 and found all local implementation requirements met. The direct index integration test remains unavailable because `typebox` is absent. T2 and T3 are complete; T4 remains blocked on the T1 Gentle Pi source checkout.

El diagnóstico está cerrado y el plan aprobado. No necesitamos otra fase de exploración general.

## 1. Instrucciones del coordinador

Trabajá sobre el checkout fuente correcto de Gentle Pi.

- Incorporá las reglas generales de coordinación en `assets/orchestrator.md`.
- Incorporá el procedimiento detallado de delegación, paquete de tareas, límite de intentos y revisión en `assets/orchestrator-delegation.md`.
- Regenerá la tarjeta de delegación completa utilizando el mecanismo oficial del proyecto.
- Verificá que las instrucciones específicas de Luna no se filtren a los subagentes.

## 2. Control de intentos de Hermes

Implementá en `.pi/extensions/hermes-worker/index.ts` un control real de intentos.

Reglas:
- Cada tarea debe tener un identificador único.
- Se permite un primer intento.
- Si falla, Luna debe diagnosticar el problema y proporcionar una corrección concreta antes del segundo intento.
- El segundo intento debe quedar vinculado a ese diagnóstico.
- Si vuelve a fallar, bloquear nuevos intentos equivalentes.
- Solo se puede iniciar otro ciclo con una tarea nueva que declare una hipótesis diferente y un alcance revisado.
- Qwen ejecuta las instrucciones, no decide arquitectura ni amplía el alcance.

El control debe ser verificable por código y no depender únicamente de las instrucciones del prompt.

## 3. Restricción de rutas de salida

Implementá una lista explícita de rutas permitidas, independiente de `includePaths`.

- Validar todos los archivos modificados cuando se recibe el resultado.
- Rechazar cualquier archivo fuera del alcance autorizado.
- Volver a validar las rutas al aplicar los cambios, antes de realizar cualquier escritura.
- Mantener la protección del manifiesto, los hashes y la confirmación humana existentes.

## 4. Pruebas obligatorias

Agregar pruebas para:

- Primer intento permitido.
- Segundo intento permitido únicamente con diagnóstico y corrección de Luna.
- Tercer intento equivalente rechazado.
- Nueva tarea con hipótesis y alcance revisados.
- Rechazo de archivos fuera de las rutas permitidas.
- Revalidación de rutas durante la aplicación.
- Preservación de la confirmación humana y del manifiesto aprobado.
- Ausencia de instrucciones de Luna en el contexto de los subagentes.

Ejecutar también todas las pruebas existentes de Hermes y la prueba de cierre de la tarjeta generada.

## 5. Límites que no deben modificarse

- No modificar `gentle-agents.ts` ni `agents-runner.ts`.
- No modificar `/qwen-analysis`.
- No modificar `model-router`.
- No editar copias instaladas bajo `node_modules`.
- No tocar las 168 entradas ajenas al alcance que ya existen en el workspace.
- No realizar commits, merges ni integraciones automáticas.
- No debilitar ningún control de seguridad existente.

## 6. Forma de trabajo

Trabajá en tareas pequeñas, con cambios concretos y pruebas por cada etapa.

Antes de delegar, inspeccioná el contexto y definí:
- Objetivo.
- Archivos permitidos.
- Restricciones.
- Criterios de aceptación.
- Pruebas esperadas.

Luna debe revisar independientemente cada resultado. No confíes únicamente en el informe de Hermes.

Si una tarea falla:
- Primer fallo: diagnosticar y corregir.
- Segundo fallo: detener los intentos equivalentes y realizar un análisis profundo de causa raíz.

Priorizá calidad, estabilidad y seguridad por encima del ahorro de tokens.

## 7. Informe final

Cuando termines, presentá:

1. Archivos modificados y propósito de cada cambio.
2. Pruebas ejecutadas y resultados reales.
3. Verificación de todos los controles de seguridad.
4. Problemas pendientes o limitaciones.
5. Confirmación de que los cambios siguen sin integrarse al proyecto original.

No declares terminado ningún punto que no hayas verificado realmente.

Podés comenzar la implementación.