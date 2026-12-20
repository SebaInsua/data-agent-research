# ODD Task: Data Agent Durable Recovery — T9 Reconciliation
Status: PAUSED — T9 is neither complete nor approved for integration; full independent review remains unresolved.
Scope: Reconcile the reconstructed persistence-store candidate with the runtime implementation, then validate DB-free behavior, PostgreSQL persistence, and T9-only recovery across a controlled process interruption/restart. Do not expand into T5 or unrelated recovery work.
Risk: item 1 (durable execution state and recovery correctness); item 3 (shared Agent lifecycle and synchronous/asynchronous resource behavior); item 4 (worker cancellation and heartbeat concurrency). Use only a newly created, demonstrably isolated PostgreSQL test target.

## Specs

S1: “Apruebo tu recomendación de seguir con la opción C para T9 (recuperación durable) de Data Agent.”
S2: “Tenés mi autorización para ejecutar el plan que propusiste, con autonomía técnica para tomar las decisiones necesarias dentro del alcance aprobado.”
S3: “Priorizá la calidad de la implementación, la consistencia arquitectónica y la validación mediante pruebas.”
S4: “Las etapas que requieren acceso a PostgreSQL, migraciones o pruebas de recuperación mediante reinicio siguen necesitando autorización independiente.”
S5: “No hagas commits, merges ni push sin mi aprobación.”

S6: “Quiero que continúes con T9 y lleves adelante la siguiente etapa: validación real contra PostgreSQL.

Tenés autonomía para analizar, planificar y ejecutar el trabajo. No esperes una aprobación intermedia para cada decisión técnica: evaluá las alternativas y elegí el camino que consideres más sólido.

Objetivo: validar que la implementación canónica de Research Execution Store funciona correctamente contra PostgreSQL y cumple el contrato de Data Agent.

Quiero que cubras:
- Aplicación y validación de la migración correspondiente.
- Persistencia y finalización de ejecuciones.
- Claim de trabajos y concurrencia mediante SKIP LOCKED.
- Renovación, vencimiento y recuperación de leases.
- Fencing y prevención de escrituras obsoletas.
- Rollback y consistencia transaccional.
- Persistencia de códigos de error.
- Aislamiento entre ejecuciones y pruebas concurrentes.

Tomá las decisiones sobre herramientas, estrategia de pruebas, fixtures y organización del trabajo. Utilizá Hermes o Pi Subagents cuando aporten valor y supervisá sus resultados.

Seguridad obligatoria:
- Identificá inequívocamente la base de testing antes de conectarte.
- No utilices producción ni bases de desarrollo con datos reales.
- No asumas que los puertos 5432 y 5433 son intercambiables.
- No reutilices ni limpies bases involucradas en incidentes anteriores.
- Si no podés demostrar que el destino es descartable y está aislado, detenete.
- No ejecutes operaciones destructivas sobre bases existentes.
- No apliques migraciones sobre un destino cuya identidad no hayas verificado.

Podés crear un entorno PostgreSQL de testing nuevo y aislado si resulta necesario y seguro.

Autonomía de ejecución:
- Planificá y ejecutá las pruebas necesarias.
- Corregí los defectos que encuentres dentro del alcance de T9.
- Agregá o ajustá pruebas cuando sea necesario.
- Repetí las verificaciones hasta obtener resultados consistentes.
- Actualizá la documentación ODD con evidencias reales.

No amplíes el alcance hacia T5 ni hacia la recuperación mediante reinicio si requiere cambios o autorizaciones adicionales.

No hagas commits, merges ni push.

Al finalizar, presentame:
1. Qué decisiones tomaste y por qué.
2. Qué implementaste o corregiste.
3. Qué base de datos utilizaste y cómo verificaste su aislamiento.
4. Migraciones ejecutadas.
5. Pruebas realizadas y resultados.
6. Problemas encontrados y cómo los resolviste.
7. Qué queda pendiente para considerar T9 completamente cerrada.

Priorizá la integridad de los datos, la confiabilidad y la evidencia reproducible por encima de la velocidad o el ahorro de tokens.”

S7: “Quiero que continúes con el siguiente objetivo: validar la recuperación durable real de Data Agent ante una interrupción y reinicio del proceso.

Tenés autonomía para evaluar el estado actual, planificar y ejecutar esta etapa, tomando las decisiones técnicas que consideres adecuadas.

El objetivo es demostrar que una ejecución puede recuperarse de forma segura después de una interrupción, conservando su identidad, checkpoints y estado persistido, conforme al contrato aprobado.

Podés investigar, implementar, probar y corregir lo necesario dentro de este objetivo.

Mantené las mismas exigencias de aislamiento y seguridad que aplicaste en T9. Si necesitás un entorno nuevo, preparalo de forma independiente y verificable.

No extiendas el trabajo a funcionalidades ajenas a la recuperación durable.

Al finalizar, presentame los resultados, las pruebas reales de interrupción y reinicio, los cambios realizados y las limitaciones pendientes.

No hagas commits, merges ni push.”

S8: “El resultado de T9 es satisfactorio. Considero validada la recuperación durable con PostgreSQL real.

Quiero que continúes con la revisión pendiente de los cambios, especialmente el impacto sobre el ciclo de vida compartido del Agent. Buscá una forma viable de completar una revisión independiente del alcance completo, resolvé los problemas que encuentres y verificá que las regresiones sigan pasando.

Tenés autonomía para decidir cómo avanzar. No hagas commits, merges ni push sin mi autorización.

Al terminar, presentame tu evaluación sobre si T9 está listo para integrarse o si todavía existen riesgos que debamos resolver.”

S9: “Buen trabajo encontrando y corrigiendo el problema del heartbeat durante la cancelación.

Acepto el resultado de las pruebas y mantengo T9 sin integrar hasta completar una revisión independiente confiable.

Quiero que conserves el estado actual y la evidencia. No hagas más modificaciones funcionales ni commits por ahora.

Investigá si existe una alternativa viable para revisar los cambios acumulados sin comprometer el trabajo existente. Cuando tengas una propuesta concreta, presentame tu evaluación antes de avanzar.”

S10: “Quiero cerrar formalmente esta etapa de T9.

Dejá documentado el estado final del trabajo, incluyendo:
- Implementaciones y correcciones realizadas.
- Pruebas ejecutadas y resultados verificados.
- Evidencias de recuperación durable y reinicio.
- Riesgos y limitaciones pendientes.
- Motivo por el cual T9 queda sin integrar.
- Estado de la revisión independiente.

Conservá íntegramente los cambios, archivos, worktrees y bases de datos de evidencia. No limpies, elimines, reorganices ni reviertas nada.

Marcá T9 como pausado, no como completado ni aprobado para integración.

No realices nuevas modificaciones funcionales, commits, merges ni push.

Cuando termines, presentame un resumen breve del estado final y confirmá que el entorno quedó preservado para retomarlo en el futuro.”

## Tasks

| ID | Linked Specs | Route / Allowed surfaces | Status | Commit |
|---|---|---|---|---|
| T9.1 | S1-S3 | Compare `agent/app/services/research_execution_store.py` and `_RECONSTRUCTED.py`; make the runtime-imported module the single implementation target; preserve snapshot as evidence. Include supported behavior and DB-free regressions. | done | none (commits not authorized) |
| T9.2 | S3 | Focused DB-free tests, structural checks, and independent high-risk verification. | done | none |
| T9.3 | S3, S5, S6 | Native review of a bounded work-unit candidate; honor the provider's context stop and no-commit constraint. | blocked | none |
| T9.4 | S6 | Create/verify a new isolated PostgreSQL target; never connect to existing 5432/5433 services or known incident databases. | done | none |
| T9.5 | S6 | Apply root `migrations/003_create_research_executions_table.sql` only after target proof; add and run T9-only PostgreSQL contract/integration tests. | done | none |
| T9.6 | S6 | Independent verification and exact ODD evidence for PostgreSQL validation. | done | none |
| T9.7 | S7 | Provision a new disposable recovery DB and validate real checkpoint persistence identity before connecting or migrating. | done | none |
| T9.8 | S7 | Correct the T9 async-checkpointer/runtime mismatch if needed; run a real child-process interruption/restart through the canonical worker and PostgresSaver. | done | none |
| T9.9 | S7 | Independently verify restart evidence and update this ODD record. | done | none |
| T9.10 | S8 | Independently review the complete T9 change scope, focus on shared Agent lifecycle, fix in-scope findings, and rerun regressions without commits. | blocked | none |
| T9.11 | S9 | Read-only investigation of viable alternatives to review accumulated changes without compromising the existing work; present a proposal before action. | done | none |
| T9.12 | S10 | Record the final paused status, verified evidence, remaining risks and preserved environment without functional edits or delivery. | done | none |
| T5-DB | S4, S6 | Keep T5 migration/integration scope out of this authorization. | blocked | none |
| T5-Restart | S4, S6 | T5-specific restart/checkpoint work remains out of scope; this does not block the newly authorized T9-only restart test. | blocked | none |

## Log

**L1 — User authorization (verbatim):**
```
Apruebo tu recomendación de seguir con la opción C para T9 (recuperación durable) de Data Agent.

Tenés mi autorización para ejecutar el plan que propusiste, con autonomía técnica para tomar las decisiones necesarias dentro del alcance aprobado.

Priorizá la calidad de la implementación, la consistencia arquitectónica y la validación mediante pruebas.

Al finalizar, presentame los cambios realizados, las pruebas ejecutadas, sus resultados y cualquier limitación o decisión pendiente.

Las etapas que requieren acceso a PostgreSQL, migraciones o pruebas de recuperación mediante reinicio siguen necesitando autorización independiente.

No hagas commits, merges ni push sin mi aprobación.
```

**L2 — Source-of-truth decision:** T9 must validate the runtime-imported `research_execution_store.py`; the historical `_RECONSTRUCTED.py` snapshot is provenance/evidence, not an alternate runtime implementation. Do not delete, clean, migrate, or connect to a database. The currently reported 10/13 result applies only to the reconstructed test candidate; it is not evidence that PostgreSQL or restart recovery passes.

**Historical T9 records preserved:**

**L33 - T9 Wiring Repaired (FINAL):** All parent findings corrected:
  1. Added @pytest.fixture to pool, unit_store, make_execution_params
  2. Fixed store fixture import to RECONSTRUCTED module
  3. Added yield store to unit_store fixture  
  4. Removed all non-RECONSTRUCTED module references (including sha256_hex patches)
  5. Fixture dependencies verified: unit_store uses only monkeypatch/app_env_testing
  6. All fixtures non-autouse and lazy

Candidate hash: 646209346f929e84e4cdbf788b71a5c1
Method count: 23 test methods in classes (unchanged)
Class count: 13 Test classes (unchanged)

Status: T9 in_progress - ready for parent independent verification before any test execution.

**L34 - T9 Authorized DB-Free Test Run (Parent Execution):** Parent ran 13-node subset isolated from conftest and pytest cache.

Command scope:
- Node execution count: 13 test methods selected for verification
- Isolation: `--confcutdir` flag bypasses `agent/tests/conftest.py`; bytecode disabled (`PYTHONDONTWRITEBYTECODE=1`, `-B`); cacheprovider disabled (`-p no:cacheprovider`)

Outcome: 10 passed, 3 failed

Failing methods:
- test_finalize_none_when_error_code_omitted (RECOVERED method - literal assertion fails on mocked return value)
- test_finalize_preserves_error_code_literal_NOT_HASHED (RECOVERED method - literal assertion fails on mocked return value)  
- test_claim_work_cursor_fix_verifies_green (ORIGINAL method - mocked context yields cursor but implementation expects connection with .cursor() call per 683-line implementation)

Interpretation: Version/contract mismatch between candidate and 683-line implementation. Design contract is silent on internal error_code storage format and exact mock semantics for cursor/no-work scenarios; therefore do not change candidate to force green without design clarification.

T5: blocked pending parent review of T9 result before continuing (per S7 authorization L26)
T9: in_progress - awaiting parent decision whether 10/3 outcome is acceptable given contract ambiguity

Candidate SHA-256: 024483e82558113735049a90326f181aa2a1bfded8cbce54ace0290a40845e3d

**L35 - T8 Provenance Correction (this task):** T8 candidate now corrected:
  1. Header line changed: `Reconstructed from 683-line Python module` (was 684-line)
  2. Full-file SHA-256 after correction: 488bb67687e27aade89e60d0e1eaecdc93c7f6d8fa5c65bc1e33b6775e3438b4
  3. Body SHA-256 (lines 8+): d365692e4e9d183faec4afbebc225ae8582d45a32b51ebf19ce0020480377bee
     - Note: full-file SHA differs from body SHA due to seven-line header prefix
     - Body from line 8 onward is exactly 683 lines (matching historical snapshot)
  
**L36 - T9 Test Outcome Correction:** Actual results after re-verification:
  1. test_finalize_preserves_error_code_literal_NOT_HASHED: FAILED
  2. test_finalize_preserves_multiple_error_codes_literals: FAILED  
  3. test_claim_work_cursor_fix_verifies_green: FAILED (ORIGINAL)
  4. test_finalize_none_when_error_code_omitted: PASSED (reclassified from failed)

**L37 - Cursor Defect Analysis:** `transaction_context` explicitly yields a cursor object from `conn.cursor()`, while `claim_work` implementation incorrectly calls `.cursor()` on that yielded value (`for cursor in cursor:` pattern). This is a genuine defect in the faithful snapshot candidate, not a mock-only mismatch.

**L38 - Contract Exploration Summary:** No explicit design requirement found for literal-vs-hashed internal error_code storage format. Keep test failures classified as test-derived mismatches (assertion/semantics), not spec violations.

**L39 - T9 Runtime Reconciliation and Verification:** The runtime import path is `app.services.research_execution_store`; `_RECONSTRUCTED.py` remains preserved historical evidence and is not imported by runtime. The canonical `claim_work()` uses the cursor yielded by `transaction_context` directly, and `finalize_execution()` binds `error_code` literally (including `None`). A strict `StrictCursor` DB-free regression has only `execute`/`fetchone`, so it would fail if `claim_work()` called `.cursor()` on the yielded cursor. Parent ran the explicitly selected DB-free test nodes with `PYTHONDONTWRITEBYTECODE=1`, `-B`, `--noconftest`, `-p no:cacheprovider`: **12 passed in 0.19s**. Fresh independent verification found no blocker in these targeted changes. PostgreSQL access, migrations, and restart recovery were not run and remain gated by S4.

Native review assessment escalated item 1 and reported high risk, but could not assess the broad workspace due undeclared untracked paths. After selecting only the three T9 untracked paths, native START stopped with `lens_context_budget_exceeded` before creating review authority; the candidate also contains 24 other changed tracked paths. Native continuation requires smaller reviewable commits. S5 explicitly forbids commits without approval, so T9.3 remains blocked; no reviewer capture or consent request occurred. Do not retry the same candidate or create commits without new authorization. The earlier L38 'no behavior fix authorized' note describes the historical candidate-only analysis and is superseded for the approved runtime reconciliation by L2 and this L39 entry.

**L40 - T9 PostgreSQL Authorization (verbatim):**
```
Quiero que continúes con T9 y lleves adelante la siguiente etapa: validación real contra PostgreSQL.

Tenés autonomía para analizar, planificar y ejecutar el trabajo. No esperes una aprobación intermedia para cada decisión técnica: evaluá las alternativas y elegí el camino que consideres más sólido.

Objetivo: validar que la implementación canónica de Research Execution Store funciona correctamente contra PostgreSQL y cumple el contrato de Data Agent.

Quiero que cubras:
- Aplicación y validación de la migración correspondiente.
- Persistencia y finalización de ejecuciones.
- Claim de trabajos y concurrencia mediante SKIP LOCKED.
- Renovación, vencimiento y recuperación de leases.
- Fencing y prevención de escrituras obsoletas.
- Rollback y consistencia transaccional.
- Persistencia de códigos de error.
- Aislamiento entre ejecuciones y pruebas concurrentes.

Tomá las decisiones sobre herramientas, estrategia de pruebas, fixtures y organización del trabajo. Utilizá Hermes o Pi Subagents cuando aporten valor y supervisá sus resultados.

Seguridad obligatoria:
- Identificá inequívocamente la base de testing antes de conectarte.
- No utilices producción ni bases de desarrollo con datos reales.
- No asumas que los puertos 5432 y 5433 son intercambiables.
- No reutilices ni limpies bases involucradas en incidentes anteriores.
- Si no podés demostrar que el destino es descartable y está aislado, detenete.
- No ejecutes operaciones destructivas sobre bases existentes.
- No apliques migraciones sobre un destino cuya identidad no hayas verificado.

Podés crear un entorno PostgreSQL de testing nuevo y aislado si resulta necesario y seguro.

Autonomía de ejecución:
- Planificá y ejecutá las pruebas necesarias.
- Corregí los defectos que encuentres dentro del alcance de T9.
- Agregá o ajustá pruebas cuando sea necesario.
- Repetí las verificaciones hasta obtener resultados consistentes.
- Actualizá la documentación ODD con evidencias reales.

No amplíes el alcance hacia T5 ni hacia la recuperación mediante reinicio si requiere cambios o autorizaciones adicionales.

No hagas commits, merges ni push.

Al finalizar, presentame:
1. Qué decisiones tomaste y por qué.
2. Qué implementaste o corregiste.
3. Qué base de datos utilizaste y cómo verificaste su aislamiento.
4. Migraciones ejecutadas.
5. Pruebas realizadas y resultados.
6. Problemas encontrados y cómo los resolviste.
7. Qué queda pendiente para considerar T9 completamente cerrada.

Priorizá la integridad de los datos, la confiabilidad y la evidencia reproducible por encima de la velocidad o el ahorro de tokens.
```

**L41 - Initial PostgreSQL Safety Inventory (read-only):** Docker is available (`29.9.2`) and `postgres:16-alpine` image is already present (`sha256:a0aa83bb6b608d6d3471e79745b6be0fd25f09d1ae6a2ad87bb4b0074816ffbf`). A pre-existing container named `data-agent-test-postgres-01` currently binds `127.0.0.1:5433`; it was not contacted or reused. A local bind probe for `5432` failed with `PermissionError`, so it was not used. Existing persistence validation is intentionally fixed to host `127.0.0.1`, port `5433`, database `test_research`; do not weaken or redirect that shared guard toward an unverified target. No PostgreSQL connection or migration had occurred at this point. T9.4 provisioned and verified a new uniquely named disposable container/DB on a distinct loopback host port before connecting.

**L42 - T9 Real PostgreSQL Validation:** Created container `8bfdaef70fd40cd446718fba3f37190fa3bd11b8518ac63660499c1315c9886f` from pinned local image `sha256:a0aa83bb6b608d6d3471e79745b6be0fd25f09d1ae6a2ad87bb4b0074816ffbf`; exact DB `t9_isolated_7b31f2d4`; Docker assigned host port `44811` bound only to `127.0.0.1` and container port `5432`. The container uses bridge networking, no host filesystem bind, and one exclusive anonymous local volume `0ee136d920a42ef052d5c0bea2bad9442ffa4191b2a5199d29eb6ea6c83379a1`, referenced by this container only. Docker metadata and the test fixture re-verify this identity before psycopg opens a connection. `POSTGRES_HOST_AUTH_METHOD=trust` is restricted to this bridge container and loopback publication. Existing port-5433 service and any 5432 destination were never contacted.

Before migration, the verified DB returned `current_database=t9_isolated_7b31f2d4` and no `agent.research_executions` relation. Applied `migrations/003_create_research_executions_table.sql` exactly once through `docker exec` with `psql -v ON_ERROR_STOP=1`; migration SHA-256 `36f97dd29fb2041e7a92e356e4924cbf6b6c5b7a52aa5a4f8a0c921926e42db9`. It completed `BEGIN`, `CREATE SCHEMA`, `CREATE TABLE`, six `CREATE INDEX`, `COMMIT`; postflight confirmed the table and seven total indexes (including the primary-key index). No DB object was dropped; between-case `TRUNCATE` was limited to the test table in this newly created T9 DB, never an existing database. Migration was not rerun.

Added `agent/tests/services/research/test_research_execution_store_postgres.py` with six opt-in integration tests. The fixture fails closed unless all four T9 identity settings are supplied; it verifies container/image/health/DB name/port/loopback/volume exclusivity before connection, performs a read-only psycopg identity probe, then uses only the new DB. It truncates rows only in that verified disposable T9 DB between tests. Coverage: complete 21-column migration schema, exact seven indexes and state check; persistence/finalization/error-code literal and execution isolation; row-lock SKIP LOCKED nonblocking behavior; concurrent distinct claims/tokens; lease expiry/reclaim, renewal, and stale fencing; constraint-failure rollback and post-rollback usability.

Test-first findings: first real run was 3 passed/3 failed. `finalize_execution()` returned the old `accepted` row because it opened a second pooled read before the update transaction committed; the read was moved after transaction exit. Stale-token `heartbeat()` made no DB change, but returned `True` because psycopg reported a truthy `rowcount=-1` after cursor close; it now captures `rowcount > 0` inside the context. Added regressions asserting the stored reclaim token, no stale heartbeat mutation, and post-commit state. A prior fixture-only attempt failed before any DB connection because Docker leaves the dynamic `HostConfig.PortBindings.HostPort` blank; the fixture now validates the resolved `NetworkSettings.Ports` mapping. An initial preflight shell assertion expected `t` instead of psql's `true`, exited before migration, and did not mutate the DB.

Final parent run: the six PostgreSQL integration tests plus the twelve explicitly selected DB-free regressions passed together: **18 passed in 0.86s** with `PYTHONDONTWRITEBYTECODE=1`, `-B`, `--noconftest`, `-p no:cacheprovider`, and `-ra`. Exact invocation (the four `T9_PG_*` values are the verified disposable target, not credentials):
```bash
cd agent && T9_PG_CONTAINER_ID=8bfdaef70fd40cd446718fba3f37190fa3bd11b8518ac63660499c1315c9886f T9_PG_IMAGE_ID=sha256:a0aa83bb6b608d6d3471e79745b6be0fd25f09d1ae6a2ad87bb4b0074816ffbf T9_PG_PORT=44811 T9_PG_DATABASE=t9_isolated_7b31f2d4 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. ./.venv/Scripts/python.exe -B -m pytest --noconftest -p no:cacheprovider -q -ra tests/services/research/test_research_execution_store_postgres.py tests/services/research/test_research_execution_store.py::TestConnectionAdapter tests/services/research/test_research_execution_store.py::TestLeaseClaimWithSkipLocked tests/services/research/test_research_execution_store.py::TestRequestSizeValidationPureUnit tests/services/research/test_research_execution_store.py::TestResultSizeValidationPureUnit tests/services/research/test_research_execution_store.py::TestDeadlineValidationPureUnit tests/services/research/test_research_execution_store.py::TestClaimWorkEmptyQueue tests/services/research/test_research_execution_store.py::TestFinalizeExecutionErrorBehavior
```
Independent verifier reran the PostgreSQL module: **6 passed**; its non-isolated pytest invocation reported one unrelated `PytestConfigWarning: Unknown config option: asyncio_mode` from `agent/pytest.ini`. No config change was made because it is outside T9; the final parent command suppressed that unrelated config via `--noconftest` and emitted no warning. No restart, T5, production, or development DB tests were run.

T9.4/T9.5/T9.6 are complete. T9.3 (native review) remains blocked: the previous provider stop requires smaller reviewable commits, and S5/S6 still prohibit commits without approval. T5 gates remain out of scope. S7 newly authorizes only T9's controlled process interruption/restart validation; do not broaden into T5.

**L43 - T9 Process-Restart Authorization (verbatim):**
```
Excelente trabajo con T9. Apruebo los resultados de la validación PostgreSQL y las correcciones realizadas.

Quiero que continúes con el siguiente objetivo: validar la recuperación durable real de Data Agent ante una interrupción y reinicio del proceso.

Tenés autonomía para evaluar el estado actual, planificar y ejecutar esta etapa, tomando las decisiones técnicas que consideres adecuadas.

El objetivo es demostrar que una ejecución puede recuperarse de forma segura después de una interrupción, conservando su identidad, checkpoints y estado persistido, conforme al contrato aprobado.

Podés investigar, implementar, probar y corregir lo necesario dentro de este objetivo.

Mantené las mismas exigencias de aislamiento y seguridad que aplicaste en T9. Si necesitás un entorno nuevo, preparalo de forma independiente y verificable.

No extiendas el trabajo a funcionalidades ajenas a la recuperación durable.

Al finalizar, presentame los resultados, las pruebas reales de interrupción y reinicio, los cambios realizados y las limitaciones pendientes.

No hagas commits, merges ni push sin mi autorización.
```

The existing T9 PostgreSQL container is not being reused for this stage. T9.7 created a separate disposable recovery database on a new loopback port and verified container/volume/database identity before connecting. T9.8's opt-in test is written but has not yet been run; it may terminate only the child process that the test itself spawned and must not kill or restart any existing service.

**L44 - T9 Recovery Environment and Preflight:** Created a second container `be68ef10472decb81535e4d058a0ac0545e78a1b59c980e7fa6e2e057f68baec` from the pinned local image `sha256:a0aa83bb6b608d6d3471e79745b6be0fd25f09d1ae6a2ad87bb4b0074816ffbf`; DB `t9_recovery_9ca64d12`; host port `6791` on `127.0.0.1` -> container port `5432`; exclusive anonymous volume `3c50471a6b24309348477979e447a950cb92b8cf43b1aeb4ba483f0f2e360aa7`; bridge networking, healthy, no host bind, distinct from prior T9 port 44811 and never connected to 5432/5433 services. Docker identity and volume exclusivity were asserted both before the first database probe and immediately before migration. The fresh database was confirmed empty (`current_database`, server `current_setting('port')`, absent `agent.research_executions`) and `migrations/003_create_research_executions_table.sql` was applied once; postflight confirmed the table exists and has zero rows. The first read-only `psql` preflight used `inet_server_port()` through a container-local Unix socket, which returned NULL; no migration ran in that attempt. It was corrected to check `current_setting('port')` on the container connection while Docker metadata separately proved host loopback port 6791. An initial schema probe used system Python and lacked `langgraph.checkpoint.postgres`; diagnosis found the project's `agent/.venv`, which includes `langgraph-checkpoint-postgres 3.2.1`. Using the project venv, `create_database_resources()` successfully ran `PostgresSaver.setup()` and `get_tuple()` returned no tuple for a unique probe thread. The guarded restart test source is in `agent/tests/services/research/test_research_execution_store_restart_recovery.py`. Its first real child-process run reached the canonical worker but failed before any graph node/checkpoint write; the captured traceback in a direct reproduction identified a sync/async checkpointer API mismatch. T9.8 remains in progress, and no recovery pass is claimed.

**L45 - Observed async-checkpointer defect:** The first opt-in restart test failed with the child worker finalizing `failed` before the first node ran. A read-only direct reproduction captured the exact traceback: `langgraph.pregel._loop` awaited `checkpointer.aget_tuple()`, whose base implementation raised `NotImplementedError`. The production resource factory supplies synchronous `PostgresSaver` while `_bounded_worker_task` invokes `research_graph.astream`; the synchronous saver cannot service that async graph path. The installed `langgraph-checkpoint-postgres 3.2.1` provides `AsyncPostgresSaver`. The narrow fix under evaluation preserves the existing synchronous pool/checkpointer for the legacy graph and execution store, creates a separate async pool/saver for the research graph only, wires the supervisor to that saver, and uses its async `aget_tuple` for recovery identity validation. No source fix or recovery pass is yet claimed.

**L46 - Namespace Semantics Decision:** The user selected “Adaptador con identidad lógica `research`”: retain the approved logical namespace; map it to LangGraph's physical root namespace `""` for checkpoint persistence, then expose `research` in the tuple config returned for recovery identity validation. This records the runtime distinction explicitly; it does not claim the physical database `checkpoint_ns` column contains `research`.

**L47 - First Real Interruption/Resume Pass:** Fixed the async runtime mismatch by keeping the synchronous pool/checkpointer for the execution store and legacy graph while compiling the research graph with a separate `AsyncPostgresSaver` pool. The worker identity check uses the async lookup and logical namespace adapter. Fixed resume behavior so a running execution calls `research_graph.astream(None, config=...)` after identity validation instead of resubmitting the original mapped input; the first real restart test showed that resubmitting input re-executed the prior checkpointed node. The opt-in test starts a child process, waits until Postgres exposes a durable barrier checkpoint through `get_tuple()`, verifies the stored execution/thread identity and physical root namespace, terminates only that test-owned process, reclaims the same execution with a new fencing token, and starts a second child. It asserts the adapter exposes logical `checkpoint_ns='research'`, the checkpointed node runs only once across both PIDs, the checkpoint advances, and the same execution finalizes `succeeded` with the persisted count. The async resource factory also has a fail-closed `APP_ENV=testing` guard regression. Focused command against the verified recovery DB: **3 passed in 11.50s** (guard, real lifespan wiring/cleanup, and process restart). The child imports the app before `asyncio.run`; the app selects a `SelectorEventLoop` required by psycopg async on Windows, and the test asserts that runtime loop. Adjacent worker/supervisor/store/database-isolation regression command: **67 passed in 21.66s**. A broader run also attempted `tests/test_persistence.py::test_resume_interrupted_execution_after_restart` and stopped at fixture setup with `invalid database configuration`: that unrelated test requires the legacy `APP_ENV=testing` / `DATA_AGENT_TEST_DATABASE_URL` target on port 5433. It was not redirected or run against that service. The explicit suite excluding the unavailable legacy-DB test passed all 67 cases. T9.8 is complete; T9.9 independent verification is complete.

**L49 - Independent Verification:** The independent `gentle-ai-verify` agent read this task through `## Log`, reviewed the worker, database resource factory, and restart test, and reran the focused restart module against the exact verified recovery DB. It reported **3 passed in 12.22s** and independently confirmed process ownership, execution/thread identity, logical-versus-physical namespace labeling, no checkpointed-node replay, and persisted terminal success/result. No new T9.8 defects were reported. The legacy-DB test setup error and prior native review stop remain limitations; no commits, merges, or pushes were made.

**L50 - Native Review Outcome:** Native RDD assess returned `risk=high` with the explicit item-3 escalation applied and `reviewDue` required. After declaring the intended untracked T9 files, `gentle_review inspect` returned a start route for the entire current workspace candidate (34 paths, including substantial unrelated pre-existing work). START stopped at preflight with `lens_context_budget_exceeded`; `mutation_outcome=not_started`, `authority_applicability=not_evaluated`, no review authority was created, and no reviewer ran. The provider's only continuation is smaller reviewable commit slices, but S7 forbids commits without separate authorization; no permissible continuation remains now. The independent verifier is not a substitute for this native outside view. T9.3/native review stays blocked; do not retry this exact candidate or create commits.

**L51 - Full-Scope Review Authorization (verbatim):**
```
El resultado de T9 es satisfactorio. Considero validada la recuperación durable con PostgreSQL real.

Quiero que continúes con la revisión pendiente de los cambios, especialmente el impacto sobre el ciclo de vida compartido del Agent. Buscá una forma viable de completar una revisión independiente del alcance completo, resolvé los problemas que encuentres y verificá que las regresiones sigan pasando.

Tenés autonomía para decidir cómo avanzar. No hagas commits, merges ni push sin mi autorización.

Al terminar, presentame tu evaluación sobre si T9 está listo para integrarse o si todavía existen riesgos que debamos resolver.
```

T9.10 uses a no-commit independent verifier over the complete T9-relevant surfaces and preserves the blocked native-receipt constraint. The user has authorized fixes within this review scope; no integration or delivery is authorized.

**L52 - Shared Worker Shutdown Defect and Fix:** The first independent review response was not accepted as evidence: it referenced prohibited legacy ports 5433/44811 in its test claims and described heartbeat cleanup that was absent from the then-current source. The parent did not connect to those targets. Parent source inspection found that cancelling `_bounded_worker_task()` while the graph was active bypassed `except Exception`, leaving its heartbeat task running and permitting continued lease writes during lifespan pool shutdown. A new DB-free test first failed (RED): heartbeat calls continued from 1 to 4 after cancellation. Updated `agent/app/main.py` with `_run_sync_call_to_completion()` to shield and drain synchronous store/checkpointer work before cancellation propagates; replaced the worker/supervisor store offloads with this helper. Added a `finally` to signal and cancel/await heartbeat work so cancellation preserves the running execution for lease-based recovery rather than finalizing it. Strengthened `test_worker_cancellation_stops_heartbeat_without_finalizing` to hold a synchronous heartbeat in flight and prove shutdown waits for it, then verifies no further heartbeats and no terminal finalization. Focused regression: **1 passed in 2.06s**. Before strengthening the in-flight assertion, the full permitted restart/worker/supervisor/store/isolation command against only the verified recovery DB on loopback port 6791 passed **60 tests in 26.21s**; focused strengthened test passed afterward. No connection to 5432, 5433, or 44811 was made. Native RDD review remains blocked by L50; the fresh independent-verifier report is not accepted as complete evidence because its cited `main.py` ranges do not match the current source and its per-suite test counts conflict with its claimed total. Parent-observed 60-test output is recorded separately, not attributed to the verifier.

**L53 - Review Reliability and Integration Assessment:** The parent independently confirmed the current helper at `agent/app/main.py:194`, heartbeat cleanup at `agent/app/main.py:424-445`, and the strengthened regression at `agent/tests/services/research/test_research_execution_store_restart_recovery.py:448-513`. The permitted full command was observed directly by the parent at **60 passed in 26.21s** against only the verified disposable recovery database on loopback 6791; the strengthened cancellation case was rerun afterward and passed **1/1 in 2.06s**. The two gentle-ai-verify reports are not relied upon for a full-scope independent verdict: the first described heartbeat cleanup that was absent and referenced prohibited legacy targets; the second cited stale line ranges and gave component counts inconsistent with 60 total. No new verifier attempt is made. `git diff --check` for the restart test file passed; the check for `agent/app/main.py` returned exit 2 with trailing-whitespace findings throughout the already broad worktree diff, so unrelated formatting was not mass-cleaned. Historical T9 PostgreSQL contract verification remains L42; it was not rerun against the prohibited earlier DB/port. No commits, merges, pushes, or integration were performed. Technical tests support the recovery fix, but a trustworthy complete independent review is not established and native RDD remains blocked by L50. Therefore T9 is technically test-passing but **not yet integration-ready under the requested full independent-review criterion**. The user selected “No autorizo commits”; provider-required smaller commit slices for native review cannot be created under the current disposition.

**L54 - Review Disposition (verbatim selection):** “No autorizo commits”. No commit slices will be created; native review and T9.10 remain blocked unless the user changes this authorization.

**L55 - Non-Destructive Review Alternatives (read-only investigation):** Parent verified Git state: branch `feat/hermes-worker-integration`, HEAD `f7b5473a4c2a517ecefaf321fc19e45ec0e40324`, one worktree at the project root, 25 tracked modified paths and 345 untracked paths. The tracked diff alone is 2,560 insertions/829 deletions and does not include untracked files. A generic `git diff` export is not viable as a complete review bundle: it omits the untracked T9 implementation/tests/migration, while capturing all untracked paths would mix hundreds of unrelated files and local artifacts. No patch, copy, branch, worktree, or review was created or started.

Proposal A (no commits): if the user can designate a trusted independent human reviewer with read-only access to this existing worktree, provide a bounded T9 path/hunk manifest and ask for review directly in place; this preserves all files and Git state, but depends on an independent reviewer/channel not currently available in-session. Proposal B (highest-confidence native route, only after future explicit authorization): create an isolated linked worktree/temporary branch from the current HEAD, reconstruct only the T9 changes there with a verified inventory (carefully separating mixed T9/T5 hunks), run scoped tests and make provider-required small local commits only in that worktree, then use native review; leave the current worktree untouched and do not push/merge. This requires separate explicit authorization for worktree creation and local commits, which is currently withheld. Do not export the full repository diff or retry the oversized native candidate.

**L56 - User Disposition (verbatim selection):** “Mantener T9 en pausa”. No independent reviewer was designated and no review route was started. Preserve the current worktree and evidence; make no functional changes or commits unless the user explicitly changes this disposition.

**L57 - Formal Final State: T9 PAUSED (not complete; not approved for integration)**

- **Implementation and corrections:** `agent/app/services/research_execution_store.py` is the canonical runtime store; `_RECONSTRUCTED.py` remains historical evidence. PostgreSQL checks found and fixed `finalize_execution()` reading before commit and `heartbeat()` treating a closed-cursor rowcount as success. Recovery wiring uses a separate `AsyncPostgresSaver` pool for research `.astream()` while retaining sync resources for the store/legacy graph; the logical `research` namespace adapter maps LangGraph's physical root `''` and exposes the logical identity for validation. Recovery uses `astream(None, ...)` after identity validation to avoid node replay. Windows selects `SelectorEventLoopPolicy` for psycopg async. The shared lifecycle review found and fixed heartbeat leakage on worker cancellation: synchronous DB offloads are shielded/drained before cancellation, and a `finally` stops and awaits the heartbeat without terminally finalizing the interrupted execution.
- **Verified tests:** DB-free focused regressions **12 passed**. PostgreSQL contract tests **6 passed**; combined DB-free/PostgreSQL validation **18 passed**; independent PostgreSQL rerun **6 passed**. Real restart suite **3 passed in 11.50s**, adjacent worker/supervisor/store/database-isolation suite **67 passed in 21.66s**, and independent T9.8 restart rerun **3 passed in 12.22s**. After the lifecycle fix, the initial cancellation regression reproduced RED (heartbeat continued from 1 to 4 after cancellation), then passed; strengthened in-flight-heartbeat regression **1 passed in 2.06s**. The permitted restart/worker/supervisor/store/isolation run against the recovery target **60 passed in 26.21s**; this run preceded the strengthened in-flight assertion, which was then rerun separately and passed. The legacy `tests/test_persistence.py::test_resume_interrupted_execution_after_restart` invocation stopped at fixture setup with `invalid database configuration` because it requires the prohibited legacy DB settings; no connection was made and the test was not redirected. `git diff --check` passes for the restart test file but still reports trailing whitespace in the broad `agent/app/main.py` worktree diff.
- **Durable recovery evidence:** In `test_research_execution_store_restart_recovery.py`, a test-owned child writes a durable barrier checkpoint, is terminated by the test, and the same execution is reclaimed with a new fencing token. The second child resumes without replaying the checkpointed node, advances the checkpoint, and persists `succeeded` with the expected result. Assertions distinguish physical namespace `''` from logical `research`. Migration 003 was applied once to each newly provisioned disposable T9 DB after identity/emptiness checks. The first evidence DB was `t9_isolated_7b31f2d4` at loopback port 44811; do not reuse it. The separate recovery DB is `t9_recovery_9ca64d12` at loopback port 6791, container `be68ef10472decb81535e4d058a0ac0545e78a1b59c980e7fa6e2e057f68baec`, pinned image `sha256:a0aa83bb6b608d6d3471e79745b6be0fd25f09d1ae6a2ad87bb4b0074816ffbf`, exclusive local volume `3c50471a6b24309348477979e447a950cb92b8cf43b1aeb4ba483f0f2e360aa7`.
- **Review and remaining risks:** Full independent review is not established. Two verifier outputs had material source/test-evidence contradictions and are not accepted. Native RDD assess was high with item-3 escalation; START stopped before review authority at `lens_context_budget_exceeded` for a 34-path candidate; the provider requires smaller commit slices. The user declined commits and chose to keep T9 paused, so the native route cannot proceed. T5 and unrelated recovery remain out of scope. T9 is technically test-passing in the verified areas, but **not ready for integration** until a trustworthy complete independent review is completed. No review approval is claimed.
- **Preservation check (read-only, at finalization):** Git remained on branch `feat/hermes-worker-integration`, HEAD `f7b5473a4c2a517ecefaf321fc19e45ec0e40324`, with exactly one worktree, 25 modified tracked paths, and 345 untracked paths. Docker inspection found both evidence containers running and healthy, with their existing local volumes mounted: `8bfdaef70fd40cd446718fba3f37190fa3bd11b8518ac63660499c1315c9886f` at 127.0.0.1:44811 using volume `0ee136d920a42ef052d5c0bea2bad9442ffa4191b2a5199d29eb6ea6c83379a1`, and the recovery container above at 127.0.0.1:6791. Both volume objects remain present. This final check used Docker/Git metadata only; no DB connection was made. No file cleanup, deletion, reorganization, rollback, worktree/branch creation, commit, merge, or push was performed. Only this ODD record and tracking metadata were updated for closure. T9 stays paused for future resumption.
