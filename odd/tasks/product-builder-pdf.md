# Feature: product-builder-pdf

Build the first sellable digital product: a professionally designed PDF generated from the gate-2-approved executor artifact (`product_jsonb`). Implemented in the backend. v1 scope: cover + table of contents + ficha técnica + body sections. Video/image generation is out of scope (future work).

## Status

- **Done & verified (T1–T6)**: `e0743c9` (agent `_sanitize_body` fix), `287e46d` (`product_builder` service + reportlab/pillow pins), `eef1ff7` (`GET /product` route).
- **Gate-2 defect fixed (T7)**: `358257a` — idempotent re-decision branch in the route + dict-row-safe `create_executor_decision` (`_row_value`). Backend regression 454 passed.
- **Job `796fb5d1` approved & verified**: decision `cb2d52e1` persisted (actor `c42f7f8a`); re-approval confirmed idempotent through the real HTTP flow (no 409). PDF `recetario-vegano-semanal.pdf`, 36 pages, cover + TOC + body + ficha.
- **Consolidated into `main`**: fast-forward `8dba43a..358257a` (53 commits, 78 files, +12154). Both suites green on `main`: backend 454 passed, agent 464 passed / 35 skipped. **`main` is 53 commits ahead of `origin/main`, NOT pushed.**
- **Pending (user decision)**: V3 release — push `main` to `origin/main` and/or tag `v3`. Deferred by the user («Esperar / probar la UI primero»); UI now verified.
- **Deferred**: video/image generation (future work).

## Specs

- **S1** — User (verbatim): «Pdf con diseño lo mas profesional posible, tene en cuenta que la idea es ir desarrollando un producto para luego vender». The product is a PDF intended for sale; the design must look professional (cover, typography, page numbers, table of contents).
- **S2** — User (verbatim): «Cuerpo + portada + índice + ficha». v1 scope: body sections + cover page + table of contents + ficha técnica (spec sheet: title, value proposition, success criteria, audience, format).
- **S3** — Location decision (agent): implemented in the **backend** as a service + HTTP endpoint. Rationale: the approved artifact is persisted in the backend DB (`executor_artifact_versions.product_jsonb`) and the backend already carries `markdown-it-py`/`Jinja2`; the backend serves downloads. User deferred the choice («Eleccion tuya»).
- **S4** — Honesty: the PDF renders the real artifact content and never fabricates. Known content gaps coming from the executor (e.g., a declared recipe count below the promised count) must not be silently hidden.
- **S5** — The product builder never publishes anything; it only produces the PDF artifact. (Consistent with the executor's no-publish constraint.)

## Tasks

| ID | Spec | Route | Commit |
|----|------|-------|--------|
| T1 | S1 | backend — PDF render dependency: reportlab==5.2.0 + pillow==13.0.0 pinned (WeasyPrint rejected: needs system Pango/GLib DLLs, smoke `libgobject` error 0x7e) | 287e46d |
| T2 | S2,S4 | backend — `product_builder` service: artifact dict -> PDF bytes (cover, ficha técnica, TOC, body sections, footer page numbers) | 287e46d |
| T3 | S3 | backend — endpoint `GET /executor-jobs/{job_id}/product` (auth, owner-scoped) renders the PDF download. Refinement: GET, not POST — the render is a pure read of stored data | eef1ff7 |
| T4 | S1-S4 | tests (13 builder + 10 route) + backend regression (451 passed / 0 failed) | verificado |
| T5 | S1-S4 | live build from regenerated artifact `796fb5d1` -> verify PDF (pages, cover/TOC/ficha) + report | hecho |
| T6 | prerequisite | fix agent `_sanitize_body` to preserve markdown newlines + 4 tests + agent regression (464 passed) | e0743c9 |
| T7 | defect | backend — gate-2 decision fix: idempotent re-decision branch + dict-row-safe `create_executor_decision` (`_row_value`) + 2 tests | 358257a |

## Log

- **L1 (user, verbatim)**: «vamos a continuar con la implementación del producto final, de momento la primer version podemos sacar un producto sencillo, luego podriamos ir agregando generacion de videos imagenes etc» — first version: a simple product; later add video/image generation.
- **L2 (user, answers)**: format = «Pdf con diseño lo mas profesional posible, tene en cuenta que la idea es ir desarrollando un producto para luego vender»; scope = «Cuerpo + portada + índice + ficha»; location = «Eleccion tuya» (agent chose backend).
- **L3 (discovery)**: the live render of the approved artifact (job `ac9667ad`) exposed that every section body is collapsed to a single line (0 newlines). Root cause: `_sanitize_body` in `agent/app/nodes/executor/content_generator.py` returned `" ".join(cleaned.split())`, destroying the markdown block structure (headings, lists, rules). Verified against the DB (source of truth), not the temp copy.
- **L4 (user, verbatim)**: chose «Arreglar sanitizer + regenerar» — fix `_sanitize_body` to preserve newlines, re-run the executor (~14 min), re-approve at gate 2, then render a clean sellable PDF.
- **L5 (work)**: `_sanitize_body` fixed to preserve newlines (commit `e0743c9`; 4 new tests; agent regression 464 passed / 35 skipped). Agent restarted with the fix; new executor job `796fb5d1-a98f-43a5-add2-fa38e363fff8` created with the original brief (Recetario vegano semanal, 25 recetas); regenerating.
- **L6 (work)**: Regenerated job `796fb5d1` finished: `review_required`, version 1, `report_status: completed`, **0 warnings**, `declared_recipe_count: 25 = promised_recipe_count: 25`; bodies now keep newlines (36–157 per section). Rendered via `GET /executor-jobs/796fb5d1/product`: 200, `recetario-vegano-semanal.pdf`, **36 pages**, 77.6 KB, cover + TOC + body + ficha, max flowable 1330 chars (no collapse). Backend slices committed: `287e46d` (service + pins), `eef1ff7` (route). Gate-2 re-approval pending (user action).
- **L7 (user, verbatim)**: «De momento esta bien asi, mas adelante vemos si existe alguna limitación y adaptamos, vamos a contin…» — satisfied with the current product quality; any limitation will be reviewed and adapted later.
- **L8 (user, verbatim)**: «Bien ahora necesito que actualices el md correspondiente con todos los cambios hasta el momento» — sync this feature doc with all changes to date.
- **L9 (work)**: Gate-2 approval defect fixed (commit `358257a`). Root cause: `create_executor_decision` unpacked `dict_row` rows positionally, so `job_status == "status"` and the guard always raised → the decision INSERT could never succeed (job reached `approved` but `executor_decisions` had 0 rows; UI showed 409). Fix: (a) idempotent re-decision branch in the route (short-circuits before the CAS transition when the job already carries the requested decision), (b) dict-row-safe reads via `_row_value`. New dict-row test; backend regression 454 passed.
- **L10 (work)**: Job `796fb5d1` repaired through the fixed endpoint: decision `cb2d52e1` persisted (actor `c42f7f8a`, digest of artifact `4d13e41a` v1). `feat/product-builder-pdf` consolidated into `main` via fast-forward `8dba43a..358257a` (53 commits, 78 files, +12154). Both suites green on `main`: backend 454 passed, agent 464 passed / 35 skipped. `main` is 53 commits ahead of `origin/main`, NOT pushed.
- **L11 (user, decision)**: chose «Esperar (probar la UI primero)» for the V3 — no push, no tag until the UI flow is verified.
- **L12 (user, verbatim)**: «Abri la pagina interactiva y hacelo vos, te autorizo a aprobarlo, cuando tengas el resultado avisame» — approved through the real HTTP flow (login → get job → POST decision). The job was already `approved`, so the re-decision hit the idempotent branch and returned decision `cb2d52e1` (HTTP 201, no 409). Gate-2 fix confirmed.