# Executor E2E hardening — recipe-split outline + corrective retry

E2E run 13 (job `696389dc`, pc2, cap 8192, 10 sections cap) failed in 13 min of
content with `sections=[]`: the planner proposed a 4-section outline ("como maximo
10 capitulos" is a cap, not a target), one section held ALL 25 recipes (502
`structured_output_failed` over the 8192 cap) and the other three failed with
«payload sin un campo 'body' string no vacio» (json_object without schema; the
retry re-sent the identical prompt). An offline graph-level repro (faked planner +
LLM, 14 jobs, 4 failures) proved the node + assemble salvage path works (1 section
still assembles as `succeeded`), so the loss was the planner's 4-section outline,
not the graph.

## Specs

S1 — Recipe-aware outline splitting. The outline prompt (`product_planner._propose_outline`,
`agent/app/nodes/executor/product_planner.py:226-260`) says «Propone un outline de como
maximo {max_sections} capitulos» with no guidance to distribute a promised recipe
count. The prompt must instruct: when the product promises N recipes/units (e.g.
"25 recetas"), distribute the main content into chapters of about 3-4 recipes each
(25 recetas -> ~7-8 recipe chapters) plus the support sections (intro, compras, uso,
precio), so each section's structured JSON fits the output budget. Evidence: run 13
error_body (4 sections, one '25 recetas' with all recipes -> 502); prompt at
product_planner.py:236-249.

S2 — Corrective retry on malformed structured payload. `content_generator._draft_section`
requests `json_object` without a schema and validates `{"body": ...}`; a wrong-shape
payload raises `_SectionOutputError` and `retry_with_backoff` re-sends the IDENTICAL
prompt (same shape miss, 3x). After the first failed attempt, the retry must append an
explicit shape reminder: respond with a single JSON object `{"body": "<texto>"} with the
exact key "body"`, no other keys, no bare text. Evidence: run 13 error_body (3x «salida
estructurada invalida: payload sin un campo 'body' string no vacio»); content_generator.py:239-292
(`_structured_body`, `_draft_section`), 293-333 (`_draft_with_retry`).

## Tasks

T1 — S1: recipe-splitting guidance in the outline prompt + prompt test
(`agent/app/nodes/executor/product_planner.py`, `agent/tests/test_executor_product_planner.py`).
Commit: `2ecdc8b`
T2 — S2: corrective retry hint after the first attempt + retry test
(`agent/app/nodes/executor/content_generator.py`, `agent/tests/test_executor_content_generator.py`).
Commit: `db952b3`

## Log

Slice boundary: this feature is the last slice of branch `feat/executor-high-impact`
(~4516 authored lines in 9 commits since origin/main; the rest belong to
`executor-high-impact`, `executor-quality-wave-2` and `executor-quality-wave-3`).
Delivery shape (PRs encadenados vs squash) is a publishing decision, deferred.

L1 — User request (verbatim, E2E): «prueba end-to-end completa: (1) correr investigación,
(2) aprobarla, (3) crear el producto, (4) verificar el resultado de la investigación por
separado, (5) verificar el producto contra el brief otorgado, (6) veredicto honesto de si
está listo para publicar y vender.» Brief: recetario digital low carb argentino, 25 recetas,
ingredientes de supermercado de barrio, PDF, Hotmart (mujeres 35-55 en Argentina).

L2 — Run 13 (`696389dc`, pc2, cap 8192): 12.8 min content, EXECUTION_FAILED in
`assemble_product` with `sections=[]`. error_body: 4 sections failed — 'Introduccion y
propuesta de valor', '25 recetas', 'Como usar el producto', 'Precio y lanzamiento':
3x «payload sin un campo 'body' string no vacio» + 1x «El servicio de IA respondió con
un error» (502). All four say «la seccion» (none is a format-element block) -> the
outline had exactly those 4 sections and zero surviving elements. Graph-level offline
repro: node + assemble salvage verified (1 section -> `succeeded`). Root cause: the
planner's outline prompt caps at 10 without a target and never distributes a promised
recipe count; '25 recetas' landed in one section (10k+ tokens -> 502) and the shape
errors never got a corrective hint.

L3 — Run 14 (`facc60c5`, execution `8157a512`, pc2, cap 8192, conc 2, deadline 40):
**S1 confirmed** — an offline probe of `_propose_outline` with the same brief returned
a 10-section outline (llm source, 25s): 7 recipe chapters of 3-4 recipes each
(4+4+4+3+3+3+4 = 25) + 3 support sections, plus 4 format elements (recipe_card,
checklist, table, weekly_plan). 14 content jobs, **42.5 min of content then
DEADLINE_EXCEEDED** (latch finalized; `result_body` NULL, `error_body` empty). First
run where sections actually drafted end to end (run 13 was fast because most
sections failed fast). Pace: 3.04 min/job at conc 2.

L4 — Run 15 (`fb927d82`): one variable — backend `EXECUTOR_JOB_DEADLINE_MINUTES=55`
(agent unchanged: pc2, cap 8192, conc 2, outline default 10). Levers held in reserve:
outline cap 8 (12 jobs), conc 3, cap 6144.

L5 — Run 15 (`fb927d82`, deadline 55): **SUCCEEDED in 43.3 min of content** — the
first executor run to complete after 15 attempts. Product verified against the brief:
14 sections (Portada + 9 capitulos + 4 elements), 93,544 chars, **25 unique recipes
R-01..R-25** (= promised_recipe_count), warnings [] errors [], sections_ok 14 /
failed 0, provenance outline=llm. Recipe cards carry porciones/tiempo/dificultad/
ingredientes en medidas caseras/pasos; voseo rioplatense; 0 CJK artifacts;
supermercado x34, barrio x20. spec: marketplace=hotmart, format=PDF, price_band=None;
bonus_plan [weekly_planner, checklist]; media_plan needed for Portada. Backend:
`review_required`, version 1, 1 attempt succeeded. Gaps for the publish verdict:
no price/launch section in the book (price_band None), weekly_planner bonus derived
but no matching section, proofread was disabled for the run (deep proofread of the
25 recipes pending), and the brief-derivation contamination (title_stem "academia
digital de ventas") still needs a manual correction upstream.

L6 — Run 16 (`8fd91093`, pc1 light 72 tok/s, proofread ON, rich 3600, deadline 60):
**succeeded in 59.5 min — margin 30s to the deadline.** Product: 13 sections,
79,695 chars, **23/25 recipes** (R-06/R-07 lost), 1 section failed ("Recetas 5-8",
"El servicio de IA respondio con un error" = 502 after 3 attempts), 2 warnings
(last section proofread skipped at ~95s remaining — draft kept; failed section has no
content). sections_ok 13/1. Backend reconciled only via lazy per-job GET:
`poll_executor_execution_until_terminal` budget is 240x5s = 20 min with a stale
"15-min Agent deadline" comment — it gives up long before a 60-min run ends; run 15
reconciled because it happened to be GET, run 16 needed a manual GET.

Comparison: run 15 (no proofread) = 25/25, 0 failures, 43.3 min. Proofread ON cost
+16 min and completeness regressed; the 28-31 min estimate was 2x short (rich
proofread of large sections is expensive). Recommendations: poller budget =
deadline + margin; salvage on deadline; 502 resilience for normal-size chapters;
deadline 70-90 or outline cap 8 to regain margin.