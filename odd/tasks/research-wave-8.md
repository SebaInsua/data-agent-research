# Research wave 8 — de hechos a decisión de venta

Cierre ola 7: residuals R1–R5 resueltos (762/35; live facts con precio + bands real). Wave 8 ataca el
cuello de botella del objetivo: **candidatos 0 en r2/r3** (la evidencia buena no se convierte en
producto vendible) + volumen de ventas + fit ES (hotmart) + Reddit.

## Specs

- **S1** (objetivo, verbatim): «El objetivo es investigar el mercado de productos digitales para poder
  vender, que tan cerca estamos de lograr el objetivo?» — respuesta medida: ~60–65%; capa de evidencia
  resuelta, faltan candidatos consistentes, volumen de ventas y fit ES verificado.
- **S2** (autorización, verbatim): «Como vos prefieras, quiero que a partir del estado actual propongas
  los proximos pasos para lograr el objetivo, estas autorizado» — propuesta y ejecución.

## Diagnóstico (exploration de apertura, 2026-12-26)

- `rank_candidates` → `build_candidates(evidence)` (`candidate_scoring.py:277`): **excluye todo item sin
  `commercial.marketplace`** (`:288`).
- Live wave 7: r1 = 52 connector con bucket `commercial` (gumroad) → 5 candidatos. r2/r3 = 32–35
  connector (itch.io) con facts (price 2.0, ratings) pero **0 commercial** → 0 candidatos.
- `MARKETPLACE_DOMAINS` (`commercial_extraction.py:13`) ya mapea itch.io, gumroad.com, hotmart.com,
  etsy.com, payhip.com — el host→marketplace está resuelto.
- `_commercial_of` (`candidate_scoring.py:122`): lee `source_metadata.commercial`.
- Consecuencia: los facts observados (ola 6/7) no alimentan la generación de candidatos. Ese es el eje.

## Tasks

- **T1** (S1): candidatos desde facts — `build_candidates` acepta items con `facts.price` numérico sin
  bucket commercial; marketplace por MARKETPLACE_DOMAINS desde host; price/currency/reviews/sales desde
  facts; dedup (marketplace, stem) y ranking intactos. TDD RED→GREEN + PRESERVE commercial. Route: parent.
  Commit: **`9d129d2`** — 9 tests RED (4 failed nuevos / 5 pinean gate+PRESERVE) → GREEN 9/9;
  suite research **547/2** (538+9). `Risk: item 3` (código compartido con rank_candidates/evaluator —
  verificado vía suite completa + 2 PRESERVE).
- **T2** (S1): `sales_count` hotmart — probe live de página de producto hotmart marketplace (T4 seed +
  T5 UA) por «más de N copias» → extracción (regex o prompt LLM) → `facts.sales_count`. Probe primero. Route: parent. Commit: **PENDING**.
- **T3** (S1): verificación hotmart ES end-to-end — run live con mercado ES (electricistas/plomeros MX)
  verificando evidencia commercial hotmart + facts + candidatos > 0 (prueba de fit ES). Route: parent. Commit: **PENDING**.
- **T4** (S1): Reddit on — `REDDIT_CLIENT_ID`/`REDDIT_CLIENT_SECRET` (app gratis usuario) + smoke del
  connector. Route: **usuario** (env) + parent (smoke). Commit: —.
- **T5** (S1): regresión completa + 3 runs live + cierre docs. Route: parent. Commit: **PENDING**.

Routing: todo parent (inline). T1 es un fix acotado en `candidate_scoring.py`; T2–T3 necesitan probes/runs
live que el parent ejecuta mejor en contexto.

## Commits de la ola

| Task | Commit | Slice boundary |
|---|---|---|
| T1 | `9d129d2` | 29441/115 |
| T2 | PENDING | — |
| T3 | PENDING | — |
| T5 cierre | PENDING | — |

## Log

- **L1** (usuario, verbatim): «Como vos prefieras, quiero que a partir del estado actual propongas los
  proximos pasos para lograr el objetivo, estas autorizado» — sobre el diagnóstico de cierre de ola 7
  (commit `32ee173`; 762/35; live r1 10 facts con precio + band real sample 30; r2/r3 0 candidatos;
  residuals: payhip Cloudflare 403, itch free sin price meta, candidatos 0 eje evaluador, Reddit env off,
  rama 29205/114 sin entregar). Propuesta aceptada por el usuario («como vos prefieras»).