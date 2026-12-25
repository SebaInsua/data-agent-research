# research-quality-audit

Auditoría completa del proyecto centrada en las debilidades del subsistema de research, con objetivo de mejorar la información que el research entrega al agente ejecutor usando únicamente meios gratuitos. Audit read-only; el entregable es un reporte de debilidades + recomendaciones priorizadas.

## Specs

- **S1** (verbatim): «te voy a pedir que hagas una auditoria completa del proyecto»
- **S2** (verbatim): «te centres especificamente en atacar las debilidades del research»
- **S3** (verbatim): «busca formas de mejorar de manera gratuita el research para poder darle mejor información al agente ejecutor»

## Tasks

- **T1** (S1, S2): Explorar el pipeline de research — grafo, nodos (planner, worker, evaluator, candidate_scoring, aggregator, report), prompts LLM, scoring/ranking y handoff `executor_brief.py`. Route: gentle-ai-explore. Commit: —
- **T2** (S1, S2): Explorar la capa de datos/búsqueda — conectores (gumroad, hn_algolia, reddit, trends, wikipedia, page_enrichment), trailsearch_adapter, search_provider, SearXNG, dedup, geo/idioma. Route: gentle-ai-explore. Commit: —
- **T3** (S1, S3): Evidencia previa — AUDIT_FINDINGS.md vigente, docs/evaluations, benchmarks, task_log y fallos de calidad conocidos (job 137551c9). Route: gentle-ai-explore. Commit: —
- **T4** (S1–S3): Síntesis — reporte de auditoría: debilidades priorizadas + mejoras gratuitas para alimentar mejor al ejecutor. Route: inline (parent). Commit: —

**Estado**: T1–T4 completadas. Reporte: `docs/audit-research-quality-2026-12-25.md` (12 debilidades D1–D12, 5 olas de fixes gratuitos).

## Log

- **L1** (user, verbatim): «Okey de momento la velocidad es aprox un 50/55% peor que el otro, pero quiero ver la capacidad de analisis, te voy a pedir que hagas una auditoria completa del proyecto y te centres especificamente en atacar las debilidades del research, busca formas de mejorar de manera gratuita el research para poder darle mejor informacion al agente ejecutor»
- **L2** (evidence, 2026-12-25): explorers A/B/C completados. Hallazgo estructural: el pipeline de research tiene **cero llamadas LLM** (spot-check: `planner.py:9-12` documenta el des-wiring por Ollama bloqueante). Causa raíz de D1 confirmada: el brief toma el top candidate global sin filtro de relevancia (solo `_build_niche_ranking` filtra) e ignora `niche_ranking` en niche_discovery. Adapter SearXNG manda solo `{q, format}` (spot-check `trailsearch_adapter.py:204`). Settings de SearXNG fuera del repo (se pierden en recreate). Scoring = cobertura; PLATFORM_FEES solo Gumroad → sellability 0 en el resto. Área `problems` muerta (hallazgo 5, 4 experimentos nunca corridos). Reporte consolidado: `docs/audit-research-quality-2026-12-25.md`. Audit read-only; implementación de las olas = decisión del usuario.