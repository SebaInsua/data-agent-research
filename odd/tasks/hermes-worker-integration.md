# Hermes Worker integration
Feature: expose an isolated Hermes implementation worker through a new Pi extension.
Risk: item 2 (approved-apply manifest integrity) and item 4 (concurrent file writes).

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

### S9 — Isolate host Git configuration
> Impedir que Git ejecute hooks o configuraciones globales del host.

### S10 — Bind applied files to reviewed diff
> Garantizar que el conjunto de archivos aplicables coincida exactamente con el diff y los hashes revisados, incluyendo archivos ignorados.

### S11 — Exclude sensitive configuration
> Endurecer la exclusión de configuraciones sensibles.

### S12 — Close apply TOCTOU and protect backups
> Eliminar la ventana TOCTOU durante la aplicación, protegiendo los backups y verificando nuevamente los archivos antes de reemplazarlos.

### S13 — Apply only approved diff and hashes
> Ningún archivo fuera del diff y los hashes aprobados pueda aplicarse.

### S14 — Preserve post-validation concurrent changes
> Ningún cambio concurrente posterior a la validación pueda sobrescribirse.

## Tasks
- T1 | S1-S6 | Implement the standalone tool, isolated disposable workspace/container lifecycle, and complete result capture | inline | commit: eccea69d60392e3718189a2b114d8c53d8515598
- T2 | S7 | Implement a digest-bound, explicit human approval gate; reject stale or changed diffs | inline | commit: eccea69d60392e3718189a2b114d8c53d8515598
- T3 | S8 | Test registration and run one harmless real task in a synthetic workspace; verify diff and cleanup | inline | commit: eccea69d60392e3718189a2b114d8c53d8515598
- T4 | S1-S8 | Independently verify security boundaries, cleanup, approval invalidation, and checks | gentle-ai-verify | commit: eccea69d60392e3718189a2b114d8c53d8515598
- T5 | S1-S8 | Follow native RDD assessment/review if enabled; close remaining checks | parent | dropped: explicitly stopped by user
- T6 | S1-S8 | Read-only technical audit and report; no implementation, approval, or integration | parent | no code commit
- T7 | S9 | Isolate Git from host global configuration and hooks; add regression tests | inline | working tree only; do not commit
- T8 | S10 | Force complete snapshot diff and bind exact changed paths/content to approval; test ignored files | inline | working tree only; do not commit
- T9 | S11 | Reject sensitive shell/environment and credential configuration paths; add regression tests | inline | working tree only; do not commit
- T10 | S12 | Recheck moved backups and install without overwriting concurrent files; test rollback/conflict paths | inline | working tree only; do not commit
- T11 | S9-S12 | Run full focused suite, integration smoke test, and independent verification | parent | working tree only; do not commit
- T12 | S13 | Bind the diff, apply paths, and before/after hashes to a reviewed manifest; reject any post-review candidate mutation | inline | working tree only; validated (uncommitted)
- T13 | S14 | Test and close concurrent-edit races after base validation and backup movement; preserve concurrent content | inline | working tree only; validated (uncommitted)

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
- L4 — Human selected “Autorizar las 4 ejecuciones” for the native review forecast: four reviewer model runs across risk, resilience, readability, and reliability.
- L5 — User decision/request (verbatim):
> Detené la revisión nativa de Gentle AI por ahora. No configures modelos adicionales ni modifiques perfiles de sesión.
>
> Continuá con la revisión técnica del cambio usando las capacidades disponibles de Luna. Identificá riesgos, errores y problemas de integración.
>
> No apruebes ni integres el commit automáticamente. Informame los hallazgos y el estado real de la implementación.
- L6 — Read-only technical review confirmed host Git global hooks can run from the snapshot `git commit` despite `GIT_CONFIG_NOSYSTEM=1`; an isolated repro observed the hook. A second isolated repro confirmed `git add --all` omits ignored outputs while the extension's filesystem candidate still includes them for apply. `validateRelativePath` also accepts `.envrc` and `.config/gh/hosts.yml`; apply has a check-to-rename race for concurrent edits.
- L7 — Native high-risk review remained unapproved: no reviewer model launched because the `review-risk` route had no model configured. User explicitly stopped native review; no session profile/model configuration was changed.
- L8 — User-authorized correction request (verbatim):
> No apruebes ni integres el commit `eccea69d60392e3718189a2b114d8c53d8515598`.
>
> Corregí los cuatro hallazgos identificados en la revisión:
>
> 1. Impedir que Git ejecute hooks o configuraciones globales del host.
> 2. Garantizar que el conjunto de archivos aplicables coincida exactamente con el diff y los hashes revisados, incluyendo archivos ignorados.
> 3. Endurecer la exclusión de configuraciones sensibles.
> 4. Eliminar la ventana TOCTOU durante la aplicación, protegiendo los backups y verificando nuevamente los archivos antes de reemplazarlos.
>
> Condiciones:
> - Preservá el commit actual como referencia.
> - No modifiques gentle-agents.ts ni agents-runner.ts.
> - No amplíes el alcance de la extensión.
> - Agregá pruebas de regresión para cada hallazgo.
> - Ejecutá las pruebas existentes y las nuevas.
> - Repetí la prueba integral de Hermes después de corregir los problemas.
> - No integres ni publiques cambios.
>
> Tomá las decisiones técnicas de implementación de forma autónoma. Informame únicamente cuando tengas los cuatro problemas corregidos y validados, o si encontrás un bloqueo real.
- L9 — T7 RED/GREEN: added an isolated Git subprocess regression using a hostile user-global `core.hooksPath`, `GIT_CONFIG_COUNT`/parameters and template directory. RED failed because the sanitized environment helper did not exist; GREEN passed after snapshot Git config, templates and hooks were isolated. The test's pre-commit marker stayed absent.
- L10 — T8 RED/GREEN: an isolated snapshot regression includes a `.gitignore`-ignored new file in `--binary` diff and `--name-only -z` path set. Snapshot baseline is created before the task prompt; force-add stages the explicit workspace content. Runtime refuses to create an apply candidate if filesystem and Git diff path sets differ.
- L11 — T9 RED/GREEN: added regression inputs for `.envrc`, shell startup files, `.config` authentication files, cloud/Kubernetes/GPG credential roots and related credential filenames. The suite failed first on `.envrc`; expanded deny rules now reject all named cases.
- L12 — T10 RED/GREEN: apply tests simulate a concurrent edit before backup rename and a concurrent file creation after backup. Moved base content is re-hashed; mismatches restore/preserve it. Installation uses no-replace hard links; backups use a fresh per-run directory and are retained on rollback conflicts. The legacy backup filename collision sentinel remained unchanged. All six focused tests pass.
- L13 — T11 final checks: the 6-test Node suite, Node/Python syntax checks, `git diff --check`, and independent S9-S12 verification passed. Fresh Pi smoke used catalog model `ollama/qwen3.5-9b-128k`; Hermes used pinned `qwen3.5:35b-a3b-q4_K_M` and returned exit 0, `probe.txt` diff, SHA-256 `7ec7237af5381558945a6ce51ffcfb58ef77e224031cc569ea7285dd7546aab9`, `cleanupErrors: []`, and `applied: false` with approval required. The scratch project stayed unchanged; run-specific containers, network and temp workspace were absent after cleanup. The first test wrapper exited 1 because it parsed the current JSON event shape incorrectly and compared empty resource lists; parsing the captured `agent_end` toolResult directly confirmed success. The old Pi model ID was absent from Pi's catalog, so the available configured model was used without changing settings. No native review, commit, merge or publish.
- L14 — User request (verbatim):
> Buen avance. La implementación y la prueba integral quedan aceptadas funcionalmente.
>
> Antes de aprobar el commit, cerrá exclusivamente los riesgos pendientes del item 2 (seguridad) y el item 4 (concurrencia).
>
> Verificá mediante pruebas concretas que:
> - Ningún archivo fuera del diff y los hashes aprobados pueda aplicarse.
> - Ningún cambio concurrente posterior a la validación pueda sobrescribirse.
>
> No repitas pruebas de infraestructura ni modifiques componentes fuera de hermes-worker.
>
> Si ambos riesgos están resueltos, presentame el estado final del commit y el diff para aprobación humana. No hagas commit adicional, merge ni integración.
- L15 — T12 RED/GREEN: a test mutated `changedFiles` and `afterFiles` inside the human-confirmation callback. RED showed the unauthorized `outside.txt` candidate was applied instead of rejected. The apply manifest now binds the diff SHA-256, changed paths, and per-file before/after SHA-256; it is returned to the caller, required by `hermes_apply`, displayed in the explicit confirmation, and rechecked before/after confirmation and at apply entry. GREEN rejected both the injected path and altered approved bytes before writing; T12 plus T10 focused tests pass (2/2).
- L16 — T13 verification: tests exercise an edit after base-file precheck, an in-place write to the moved backup after its first hash, a new concurrent target before installation, and a project edit while the human confirmation prompt is open. Each case preserves the concurrent bytes and rejects the apply; the full Hermes unit suite passed 8/8. No Docker/Hermes infrastructure was rerun.
