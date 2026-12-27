# research-wave-4

**Estado: CERRADO** (2026-12-26). Regresión completa `tests/`: **579 passed / 35 skipped, exit 0** (job-11; = 596 Ola 3 − 3 tests del flag − 14 tests hotmart/registry). Decisión del threshold: **mantener 60** documentada en `docs/research/WORKFLOW_AUDIT_STATUS.md` §8.

Ola 4 de la auditoría de research (`docs/audit-research-quality-2026-12-25.md`): higiene — D11 (dead code + docs stale + decisión del threshold).

## Specs

- **S1** (D11, verbatim del reporte): «`connector_registry.py` + `connector_base.py` + `hotmart_mock.py`: mock puro detrás de `use_commercial_connectors`, que nada en `app/` activa nunca. Docs stale: `docs/ai-context/research/AUDIT_STATUS.md`, `RESEARCH_WORKFLOW_BASELINE.md` (threshold 100→60, "no ventas"→`has_sales_data`); threshold del worker deriva 100→75→60 sin decisión documentada (FASE_1 dejó la decisión abierta). **Fix gratuito**: retire + sync de docs.»
- **S2** (user, verbatim): «Segui con la ola 4»

## Tasks

- **T1** (S1): retire del cluster muerto — `connector_base.py`, `connector_registry.py`, `hotmart_mock.py`, `product_insight.py` (usado solo por el cluster), bloque `use_commercial_connectors` del worker, y los tests que lo pinnan (`test_research_worker.py` 3 tests, `tests/services/research/test_connectors.py` completo). Route: inline (parent; unidad única de retire → no dispara writer rule). Commit: **84fe447**. Risk: none (borrado de código inalcanzable; el flag no lo setea nadie). Verificación: 435 passed / 11 skipped en research+services.
- **T2** (S1): decisión del threshold (mantener 60, documentar: deriva 100→75→60 + evidencia N2 de Ola 2: 0 drops live) + sync de `docs/research/WORKFLOW_AUDIT_STATUS.md` (§5/§6 «no ventas» → `has_sales_data` en `evaluator.py:292-297`, §8 threshold 100 → 60 con resolución). Route: inline (parent). Commit: **f7a06e1**. Risk: none.
- **T3**: regresión completa + cierre. Route: inline (parent). **579 passed / 35 skipped, exit 0** (job-11). Commit: docs de cierre.

## Log

- **L1** (user, verbatim): «Segui con la ola 4» — Ola 4 del reporte `docs/audit-research-quality-2026-12-25.md` (Olas 1-3 cerradas: 1 → a5dc124/f99432c/4ba31ac/8b70e9d; 2 → 5d0ee83/01ca457/70d64dc/0ab5700; 3 → 692b30f/f14b66c/073e840). Exploración previa del parent: el flag `use_commercial_connectors` no lo setea nadie (sin setter en graph/schemas → siempre False); `product_insight.py` solo lo usan `connector_base.py`/`hotmart_mock.py`; los docs stale citados por el reporte (`docs/ai-context/research/AUDIT_STATUS.md`, `RESEARCH_WORKFLOW_BASELINE.md`) no existen con esos nombres — los reales son `docs/research/WORKFLOW_AUDIT_STATUS.md` (secciones 5 y 8 con «no ventas» y threshold 100) y `docs/analysis/AUDIT_STATUS_RESEARCH_RUN.md`; el threshold vive en `worker.py:334` (`len(observation) < 60`).
- **L2** (evidence, 2026-12-26): Retire verificado: los 4 módulos + bloque worker (:300-321) + import defensivo (:20-23) + 3 tests del flag (contiguos :52-195) + 14 tests hotmart/registry (`tests/services/research/test_connectors.py`, archivo completo). Confirmado que `test_worker_market_missing` testeaba la validación del bloque (otros tests pasan `market: None` sin ValueError) → eliminado junto con los demás. Suite research+services 435/11 post-retire; regresión completa **579/35 exit 0** (= 596 − 17). **Decisión del threshold**: mantener 60 — deriva 100→75→60 sin decisión en FASE_1, consolidada con N2 (Ola 2: 0 drops en 19 queries ES reales; bajarlo solo dejaría entrar snippets cortos). Registrada en WORKFLOW_AUDIT_STATUS.md §8. **Slice boundary**: rama `feat/product-visual-media` ≈ 24494 líneas / 95+ commits sobre origin/main; wave-4 = 84fe447, f7a06e1 + docs. Queda: **Ola 5** (D12 planner con LLM Strata — decisión de producto) y Fase 1b (EXECUTOR_LLM_MODEL).