# Feature: executor-section-retry

Retry once for sections lost to transient service errors (S1) and honest
recipe-count detection so the assembler can declare what it delivered (S2).
Branch: `feat/executor-high-impact`. Validation basis: run 17 (22 unique
R-xx mentions but only 17 real recipe headers; 2 sections lost to
ServiceUnavailableError; `declared_recipe_count: null`).

## Specs

### S1 — Second pass for failed sections (T1, route: worker A)

- After the waves loop in `content_generator` (the node function), collect the
  jobs whose result was a failure (`ok == False`). When at least one failed,
  `EXECUTOR_SECTION_RETRY_ENABLED` is true (default true), and no lifecycle
  stop is signalled:
  - Sleep `EXECUTOR_SECTION_RETRY_COOLDOWN_SECONDS` (default 60.0) once.
  - Re-run each failed job ONCE, sequentially, in outline order, through the
    same `_run_job` path (so glossary/sanitization/error handling are shared).
    Before each retry, consult `lifecycle_check`; a stop suppresses the retry
    (the job keeps its original error, like a lifecycle-skipped section).
  - A successful retry replaces the failed result (section enters `sections`,
    its error disappears). A failed retry keeps the original error unchanged.
- Exactly one retry pass — never a loop. A second failure is final.
- The retry pass respects `deadline_at` only through `lifecycle_check` (the
  worker closure already stops at the deadline); no new deadline math.
- New config in `agent/app/core/config.py`:
  `EXECUTOR_SECTION_RETRY_ENABLED: bool = True`,
  `EXECUTOR_SECTION_RETRY_COOLDOWN_SECONDS: float = 60.0`.
- Tests: one new file `agent/tests/test_executor_section_retry.py` (fake LLM
  call layer, no network): transient failure then success on retry -> section
  present, no error, one cooldown sleep; failure twice -> error survives,
  exactly two attempts; lifecycle stop before retry -> no retry call, original
  error; flag disabled -> no retry; retry pass does not re-run already-ok
  sections.

### S2 — Honest recipe-count detection (T2, route: worker B)

- Widen `_RECIPE_HEADER_ID_RE` in `agent/app/nodes/executor/assemble_product.py`
  so plain-text recipe header lines are detected: at line start (after any
  leading whitespace), optionally `RECETA`/`RECETAS` prefix (case-insensitive),
  then `R-NN` followed by one of `. : · — – -` as separator. Examples that
  MUST match: `R-01 - Revuelto cremoso`, `R-08: Crema de zapallo`,
  `R-12 – Milanesa de pollo`, `RECETA R-05: CREMOSO DE PALTA`,
  `receta r-06: frittata`. Existing `##`/`###` and bold-header matches keep
  working unchanged.
- False positives that MUST NOT match: mid-sentence references (`La R-03 es
  rápida`), range references (`R-15 a R-18: masas`), bullet/list references
  (`- R-01, R-02 y así`), and bare bold headers without separator (existing
  base-preparation exclusion stays).
- Consequences (do not re-engineer, just verify no regression): the same regex
  drives `_renumber_recipes`, `_validate_content` declared-count warning, and
  content_generator's recipe-section classification + completeness gate. With
  the widened regex, a run-17-style product would report
  `declared_recipe_count: 17` and the warning "el contenido declara 17 recetas
  numeradas; el brief promete 25" instead of silence.
- Tests in `agent/tests/test_executor_assemble_product.py` (plus, only if an
  existing test's fixture/pin breaks from the widened regex, minimal re-pins
  in `agent/tests/test_executor_content_generator.py` preserving each test's
  intent): each MUST-match example detected with the right id; each MUST-NOT
  example not detected; declared-count warning fires on a 17-vs-25 product;
  renumbering still correct on mixed header styles.

## Tasks

| ID | Spec | Route | Commit |
|----|------|-------|--------|
| T1 | S1 | worker A (content_generator.py, config.py, tests/test_executor_section_retry.py) | `04ccd70` |
| T2 | S2 | worker B (assemble_product.py, tests/test_executor_assemble_product.py, re-pins test_executor_content_generator.py) | `778285d` |

Workers do not commit; the parent commits per task after verification.

## Log

L1 — User request (2026-12-28, verbatim): «Dale arrancalas asi cerramos esta
etapa» — approving A + B from the run-17 analysis: (A) second pass for sections
lost to transient `ServiceUnavailableError`, (B) honest recipe-count detection
so the assembler warns "promised 25, delivered N" instead of
`declared_recipe_count: null`. Evidence basis: run 17 result
(`agent/executor-e2e-result.json`, job `3d90598f`): 2 sections failed with
"El servicio de IA respondió con un error", 17 real recipe headers, mixed
header styles (`R-01 - `, `R-08: `, `R-12 – `, `RECETA R-05:`), none matched
by the current `_RECIPE_HEADER_ID_RE`.

L2 — Verificación independiente y cierre (2026-12-28): verifier `my7xcoat-t-6cjv`
sobre `04ccd70` + `778285d` (scratch clone, read-only): **S1 MET, S2 MET, 0
blockers, 1 advisory**. S2 diferencial contra el artefacto del run 17: regex
viejo → 0 ids; regex nuevo → 17 ids y el warning "el contenido declara 17
recetas numeradas; el brief promete 25". Advisory P2b: si el lifecycle para
entre el pre-check del reintento y el check interno de `_run_job`, este
devuelve `_SKIPPED` y reemplazaba el resultado fallido (error original perdido
en silencio). **Fix inline** (parent): en el retry pass, un `_SKIPPED` conserva
`results[index]` original; pin con test de race (`test_lifecycle_stop_during_
retry_race_keeps_original_error`, RED→GREEN). Probes duraderos del verifier
commiteados: `tests/test_executor_section_retry_probes.py` (P1/P2/P3) y
`tests/test_executor_assemble_product_probes.py` (bordes del regex + contrato
de grupos). 12 tests de store-integration quedan sin verificar (requieren Postgres
de test 127.0.0.1:5433 — prerequisito ambiental, no del diff). Suite full de
cierre: job-51. Slice: rama `feat/executor-high-impact` 29 commits desde
origin/main (~8100 líneas autoradas); boundary de entrega registrado acá —
forma de entrega (PRs encadenados vs squash) pendiente del usuario. Servicios
E2E reiniciados tras el cierre para prueba manual del usuario.