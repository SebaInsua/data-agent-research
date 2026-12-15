# Hermes Worker integration
Feature: expose an isolated Hermes implementation worker through a new Pi extension.
Risk: item 2 (container isolation, untrusted worker output, and human-gated application).

## Specs

### S1 — Independent tool
> Incorporar una herramienta independiente `hermes_run` para que Luna pueda delegar tareas de implementación a Hermes cuando lo considere conveniente.

### S2 — Preserve Pi and subagents
> 1. Integrar mediante una extensión independiente de Pi.
> 2. No modificar el sistema existente de subagentes ni reemplazar Pi.
> - No modificar gentle-agents.ts ni agents-runner.ts.
> - No alterar el comportamiento de los subagentes Pi.

### S3 — Pinned, validated worker
> 3. Reutilizar la imagen Hermes v1.0.4 y la configuración que superó la prueba integral.
> 4. Mantener Safe Mode, toolset file, UID 10000 y pids-limit 128.
> - No reconstruyas la imagen ni repitas las pruebas anteriores.

### S4 — Per-run disposable workspace and isolation
> 5. Crear un workspace descartable por ejecución.
> - No acceder desde Hermes al repositorio original.
> - No habilitar herramientas de host, MCP, plugins ni execute_code.

### S5 — Complete result artifacts
> 6. Recuperar stdout, stderr, exit code y diff completo.

### S6 — Cleanup and cancellation
> 7. Garantizar limpieza del contenedor incluso ante errores o cancelaciones.

### S7 — Human review and stale-approval invalidation
> 8. No integrar automáticamente los cambios: Luna debe revisarlos y solicitar aprobación humana.
> 9. Si el diff cambia después de la revisión, invalidar la aprobación anterior.
> - No integrar cambios sin aprobación explícita.

### S8 — Validation
> VALIDACIÓN:
> Implementá la extensión, probá su registro y ejecutá una tarea real desde Gentle Shell utilizando `hermes_run`.
> Al finalizar, informá archivos modificados, pruebas realizadas, resultado de la delegación y cualquier limitación pendiente.

## Tasks
- T1 | S1-S6 | Implement the standalone tool, isolated disposable workspace/container lifecycle, and complete result capture | inline | commit: pending
- T2 | S7 | Implement a digest-bound, explicit human approval gate; reject stale or changed diffs | inline | commit: pending
- T3 | S8 | Test registration and run one harmless real task in a synthetic workspace; verify diff and cleanup | inline | commit: pending
- T4 | S1-S8 | Independently verify security boundaries, cleanup, approval invalidation, and checks | gentle-ai-verify | commit: pending
- T5 | S1-S8 | Follow native RDD assessment/review if enabled; close remaining checks | parent | commit: pending

## Log
- L1 — Original user request:

Comenzá la integración definitiva de Hermes Worker en Gentle Shell.

OBJETIVO:
Incorporar una herramienta independiente `hermes_run` para que Luna pueda delegar tareas de implementación a Hermes cuando lo considere conveniente.

REQUISITOS:
1. Integrar mediante una extensión independiente de Pi.
2. No modificar el sistema existente de subagentes ni reemplazar Pi.
3. Reutilizar la imagen Hermes v1.0.4 y la configuración que superó la prueba integral.
4. Mantener Safe Mode, toolset file, UID 10000 y pids-limit 128.
5. Crear un workspace descartable por ejecución.
6. Recuperar stdout, stderr, exit code y diff completo.
7. Garantizar limpieza del contenedor incluso ante errores o cancelaciones.
8. No integrar automáticamente los cambios: Luna debe revisarlos y solicitar aprobación humana.
9. Si el diff cambia después de la revisión, invalidar la aprobación anterior.

AUTONOMÍA:
Tomá las decisiones técnicas necesarias, inspeccioná el código existente y elegí la implementación más sencilla y mantenible. No me consultes por decisiones ordinarias ni crees documentación innecesaria.

RESTRICCIONES:
- No modificar gentle-agents.ts ni agents-runner.ts.
- No alterar el comportamiento de los subagentes Pi.
- No acceder desde Hermes al repositorio original.
- No habilitar herramientas de host, MCP, plugins ni execute_code.
- No integrar cambios sin aprobación explícita.

VALIDACIÓN:
Implementá la extensión, probá su registro y ejecutá una tarea real desde Gentle Shell utilizando `hermes_run`.

Al finalizar, informá archivos modificados, pruebas realizadas, resultado de la delegación y cualquier limitación pendiente.

- L2 — Pi registration succeeded with only `hermes_run` exposed to the smoke-test agent; the tool ran Hermes v1.0.4 against a disposable `probe.txt`, returned exit code 0 and a complete diff (`BEFORE` → `HERMES_RUN_OK`), then confirmed the parent fixture was unchanged and the worker, relay, network, and temporary workspace were removed.
- L3 — Independent verification passed S1-S8. Parent review additionally found and fixed credential-like filename acceptance and potential implicit relay-image pull; focused tests now reject the risky names and runtime checks both pinned image IDs before container creation.
