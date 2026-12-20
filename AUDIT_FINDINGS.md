# AUDIT_FINDINGS.md — Hallazgos de auditoría del Research Workflow

**Proyecto**: Data Agent v1
**Fecha**: 2026-12-05
**Motivo**: La investigación fue detenida a pedido explícito del usuario. Este archivo conserva únicamente los hallazgos ya obtenidos durante la sesión. No se implementó ningún cambio y no se inspeccionaron archivos adicionales después de la detención.

> **ACTUALIZACIÓN 2026-12-18**: el estado de varios hallazgos cambió desde esta fecha. La tabla «Actualización 2026-12-18» resume qué sigue vigente y qué ya está resuelto, para no re-auditar trabajo completado. Fuente de verdad del estado actual: `odd/tasks/data-agent-end-to-end.md`.

## Actualización 2026-12-18 — estado verificado

| Hallazgo original | Estado actual (verificado 2026-12-18) |
|---|---|
| 2.1 Bug `generate_report()` retorno plano | **CORREGIDO**: `report.py` retorna `{"report": report, "status": status}`. Los 5 scripts standalone que consumían el dict plano quedaron sin ajustar; verificar su compatibilidad si vuelven a usarse. |
| 2.2 Línea de base 27/31 (4 fallos) | **Resuelta 2026-12-18**: suite del agent re-correrda y verde — **150 passed / 34 skipped / 0 failed / 0 errors** (34 skips = tests PostgreSQL sin aprovisionar, patrón T9). Correcciones: bug real de app en ruta legacy `/run` (invoke síncrono contra grafo async-only → `async`+`ainvoke`); skip-guard en fixture `database_url` de `test_persistence.py`; `__init__.py` en `agent/tests/services{,/research}` (un `app/` huérfano en la raíz interceptaba `import app`); eliminados con aprobación del usuario 3 artefactos obsoletos de recuperación (`test_research_execution_store_{CONSOLIDATED,RECONSTRUCTED,RECOVERED}.py`). Detalle: tracker e2e L18. Backend: 124/124 (tracker e2e, L9). |
| 2.3 Worker: umbral 75 chars | **Cambió**: filtro único de **60 caracteres** (`worker.py:107-108`). La documentación que diga 100/75 está desactualizada. |
| 2.10 `database_service.py` / `main.py` | Riesgo crítico de imports rotos detectado luego (dic 2026): **resuelto** — `create_database_resources` existe de nuevo y `main.py` la importa y llama con `settings.DATABASE_URL`. |
| 2.10 `search_provider.py` (Tavily/DuckDuckGo) | **Cambió**: hoy construye el TrailSearch Adapter contra SearXNG (`TRAILSEARCH_SEARXNG_URL`, default `http://localhost:8081`), sin fallback; `TAVILY_API_KEY` se lee pero no se usa. |
| 2.10 `llm_service.py` / Ollama | Defaults de config actualizados 2026-12-18: `OLLAMA_URL=http://192.168.0.116:11434/api/chat`, `OLLAMA_MODEL=qwen3.5-9b:32k` (Ollama de la PC2). Resuelto 2026-12-18 (noche): `agent/.env` quedó sin overrides viejos (solo `DATABASE_URL` + token); aplican los defaults de PC2. |
| 6.1 Recomendación alta (corregir `generate_report()`) | **HECHA**. |
| 6.2 Recomendación alta (tests desactualizados) | **RESUELTA 2026-12-18**: suite re-correrda y verde (150 passed / 34 skipped / 0 failed / 0 errors); los tests obsoletos (artefactos CONSOLIDATED/RECONSTRUCTED/RECOVERED) fueron eliminados con aprobación del usuario. Ver 2.2 y tracker e2e L18. |
| 5 Hipótesis área `problems` | Siguen sin experimentar; fuera del objetivo actual (end-to-end funcional). La calidad de resultados queda para una etapa posterior. |

**Entorno verificado 2026-12-18**: SearXNG arriba en `:8081` vía compose existente (`agent/searxng-compose.yml`, contenedor `agent-searxng-1`, política `unless-stopped` → se levanta solo con Docker Desktop; Docker Desktop en sí no arranca solo con Windows). Adapter `trailsearch_adapter.py` verificado en vivo: 5 resultados reales parseados. Postgres arriba (5432) con `DATABASE_URL` definida. Ollama solo existe en la PC2 (192.168.0.116:11434). **Bloqueos resueltos 2026-12-18 (noche)**: usuario corrigió `backend/.env` (typo `postgre`→`postgres`) y agregó `DATA_AGENT_SERVICE_BEARER_TOKEN` a `agent/.env`; backend :8000 y agent :8001 UP. Gap crítico corregido: el router contract-v1 (`/v1/research-executions`) nunca estaba montado en `agent/app/main.py` (solo `legacy_router`); montado aditivo. Dispatch en vivo verificado: 202 accepted, idempotencia y 401 fail-closed. Verificador RDD independiente no disponible (3 intentos, causas distintas); aut-verificación inline verde — aceptación pendiente del usuario. Detalle completo en `odd/tasks/data-agent-end-to-end.md` (L15-L16).

---

**Convención de clasificación** (según `QWEN.md`):

- `VERIFIED` — comprobado mediante inspección del código o ejecución de tests.
- `HYPOTHESIS` — posible problema o causa todavía no confirmada.
- `DECISION` — decisión acordada explícitamente por el usuario.

---

## 1. Estado de la investigación

| Aspecto | Estado |
|---|---|
| Lectura y análisis del Research Workflow (nodos, grafo, estado, API, tests) | Completada |
| Verificación de la línea de base de tests (27/31) | Completada (ejecutada durante esta sesión) |
| Identificación de causas raíz de los 4 tests fallidos | Completada |
| Detección de discrepancias documentación vs. código | Completada |
| Generación de `IMPLEMENTATION_PLAN.md` (entregable original) | **No completada** — la tarea fue interrumpida |
| Modificaciones de código | **Ninguna** (el usuario lo prohibió explícitamente) |

**Alcance profundo auditado**: `agent/app/nodes/research/`, `agent/app/graph/research/`, `agent/app/api/routes/research.py`, `agent/tests/research/`. El resto del repositorio fue verificado solo a nivel de existencia/estructura. Ver sección 7 (aspectos no investigados).

---

## 2. Hallazgos identificados

### 2.1 Bug confirmado en `generate_report()` — `VERIFIED`

> **ACTUALIZACIÓN 2026-12-18**: CORREGIDO. `report.py` ahora retorna `{"report": report, "status": status}`. No re-auditar; solo verificar los 5 scripts standalone si se vuelve a tocar el archivo.

- **Archivo**: `agent/app/nodes/research/report.py`
- `generate_report()` construye un dict `report` con las claves `research_id`, `market`, `target_segment`, `objective`, `status`, `executive_summary`, `evidence_count`, `discarded`, `discarded_count`, `scores`, `findings`, `limitations`, `evidence` y **lo retorna directamente como dict plano**.
- **No** lo envuelve como `{"report": report, "status": status}`.
- LangGraph fusiona el dict retornado en el estado, pero el campo `report` del estado nunca se completa.
- Consecuencias verificadas:
  - `agent/app/api/routes/research.py` (POST `/research/run`) usa `result.get("report")` → devuelve `None`. **Bug de producción real.**
  - `agent/tests/research/test_research_graph.py::test_research_graph_runs_all_workers_and_builds_report` espera `result["report"]["evidence_count"]` → `KeyError: 'report'`.
  - `agent/tests/research/test_research_nodes.py::test_report_marks_empty_research_as_insufficient` espera `result["report"]` → mismo `KeyError`.
- **Consumidores que dependen del retorno plano** (`VERIFIED` vía grep): los scripts standalone `agent/test_components.py`, `agent/eval_end_to_end.py`, `agent/run_real_research.py`, `agent/audit_metrics_real.py`, `agent/experiment_worker_threshold.py` acceden al dict plano directamente y funcionan correctamente. Cualquier corrección del bug debe contemplar estos consumidores.

### 2.2 Línea de base de tests — `VERIFIED`

> **ACTUALIZACIÓN 2026-12-18 (cierre)**: línea de base resuelta. Suite re-correrda con `agent\.venv\Scripts\python.exe -m pytest agent/tests`: **150 passed / 34 skipped / 0 failed / 0 errors** (34 skips = PostgreSQL sin aprovisionar, patrón T9). Correcciones aplicadas: (1) bug real en ruta legacy `/run` de `research.py` (invoke síncrono contra grafo async-only → convertida a `async`+`await graph.ainvoke`, contrato externo idéntico, tests RED→GREEN); (2) `test_persistence.py`: fixture `database_url` skip-ea sin DB en vez de error; (3) `__init__.py` en `agent/tests/services{,/research}` (un `app/` huérfano en la raíz del repo interceptaba `import app` al correr archivos sueltos); (4) eliminados con aprobación explícita del usuario los 3 artefactos obsoletos `test_research_execution_store_{CONSOLIDATED,RECONSTRUCTED,RECOVERED}.py` (cobertura canónica en `test_research_execution_store.py`, verde). Fallos #1/#3 (bug 2.1) corregidos de origen; umbral worker 60 (fixture de 22 chars sigue inválido pero no está en la suite activa). Detalle completo: tracker e2e L18.

- Resultado ejecutado en esta sesión: **27/31 tests pasan (87.1%), 4 fallan**.
- Los 4 fallos y sus causas raíz:

| # | Test | Modo de fallo | Causa raíz | Clasificación |
|---|---|---|---|---|
| 1 | `tests/research/test_research_graph.py::test_research_graph_runs_all_workers_and_builds_report` | `KeyError: 'report'` | Bug de `report.py` (sección 2.1) | Bug real |
| 2 | `tests/research/test_research_nodes.py::test_evaluator_scores_evidence_coverage_not_sales` | `AssertionError` | Test desactualizado: espera "no ventas" en el rationale, pero el evaluator ya emite "No se encontraron datos comerciales." (lógica `has_sales_data`) | Test obsoleto |
| 3 | `tests/research/test_research_nodes.py::test_report_marks_empty_research_as_insufficient` | `KeyError: 'report'` | Mismo bug de `report.py` (sección 2.1) | Bug real |
| 4 | `tests/research/test_research_worker.py::test_worker_normalizes_search_results` | `assert 0 == 1` | Fixture desactualizado: el body del `FakeProvider` ("A short source snippet", 22 chars) es menor al mínimo de 75 chars y el resultado es filtrado | Test obsoleto |

### 2.3 Comportamiento del worker (`worker.py`) — `VERIFIED`

> **ACTUALIZACIÓN 2026-12-18**: el umbral de longitud cambió — hoy hay un filtro único de **60 caracteres** (`worker.py:107-108`), no 75. Verificar el resto de los detalles contra el código antes de tomar decisiones.

- **Archivo**: `agent/app/nodes/research/worker.py` (contenido completo verificado).
- Constantes definidas: `COMMUNITY_DOMAINS`, `MARKETPLACE_DOMAINS`, `COMMERCIAL_DOMAINS`, `OFFICIAL_SUFFIXES`, `PROMOTIONAL_TERMS`, `EXPERIENCE_TERMS`, `STATISTICAL_TERMS`, `COMMERCIAL_TERMS`, `GENERIC_TERMS`, `STOPWORDS`, `AREA_TERMS`, `PROBLEM_TERMS`, `SEGMENT_TERMS`.
- Funciones: `normalize_text`, `build_pattern`, `domain_matches`, `contains_any`, `classify_source_type`, `classify_evidence_type`, `classify_geographic_relevance`, `calculate_relevance`, `research_worker`, `calculate_confidence`.
- Filtrado:
  - Longitud mínima del body: **>= 75 caracteres**.
  - `minimum_relevance`: **2.5 para el área `problems`**, **3.0 para las demás áreas**.
  - Máximo **3 resultados por dominio**.
- Penalización del área `problems` en `calculate_relevance()`: −2 si no hay término de problema, −3 si no hay término de segmento, −1 si no es `user_experience` (máximo −6 acumulados).
- `excluded_terms` es un conjunto global en `calculate_relevance()` que incluye **"problemas", "problema", "dificultades"** — términos necesarios para las consultas del área `problems`.
- Clasificación de evidencias: `source_type` (6 tipos), `evidence_type` (5 tipos), `geo_relevance` (4 niveles), `relevance_score` (0–10).
- Confianza (`calculate_confidence`): cálculo ponderado con `source_weights`, `evidence_weights`, `relevance/10*0.25` y bonus geográfico.

### 2.4 Planner: consultas del área `problems` — `VERIFIED`

- **Archivo**: `agent/app/nodes/research/planner.py` (contenido completo verificado).
- Plan de investigación **hardcodeado** con 3 áreas: `demand`, `competitors`, `problems`.
- El área `problems` incluye **10 consultas** que apuntan a dominios **no indexables** (Twitter, Instagram, Facebook), frases de pain point específicas y Reddit.

### 2.5 Scoring del evaluator (`evaluator.py`) — `VERIFIED`

- **Archivo**: `agent/app/nodes/research/evaluator.py` (contenido completo verificado).
- `coverage_score = count*0.5 + domains*0.5` (máximo 10).
- `quality_score = avg_confidence*7 + geo_ratio*3`.
- `final = 0.4*coverage + 0.6*quality`.
- Lógica `has_sales_data`: verifica `evidence_type == "commercial"`. Rationale resultante:
  - `has_sales_data=True` → "Se encontraron datos comerciales."
  - `has_sales_data=False` → "No se encontraron datos comerciales."
  - `count=0` → "No se encontraron evidencias para {criterion}."
- Retorna `{"scores": scores, "findings": findings, "limitations": limitations}`.
- El texto antiguo "no ventas" fue reemplazado por la lógica `has_sales_data` (causa del fallo de test #2).

### 2.6 Aggregator (`aggregator.py`) — `VERIFIED`

- **Archivo**: `agent/app/nodes/research/aggregator.py` (contenido completo verificado).
- Deduplicación por URL base (elimina fragmento, slash final; normaliza a minúsculas).
- Genera `limitations` por: áreas faltantes, evidencia total baja (< 5), cantidad total de descartados.

### 2.7 Grafo de research y estado — `VERIFIED`

- **Archivos**: `agent/app/graph/research/graph.py`, `agent/app/graph/research/state.py`.
- Flujo: `research_planner → dispatch_research (Send paralelo) → research_worker → aggregate_evidence → evaluate_opportunity → generate_report → END`.
- `build_research_graph(checkpointer=None, worker=None)` permite inyectar un worker falso (usado en tests).
- `ResearchState` es un `TypedDict` con `merge_evidence` (dedup por URL) y `merge_counts`. Campos `report: dict[str, Any]` y `status: str`.

### 2.8 Discrepancias entre documentación y realidad — `VERIFIED`

| Documento | Afirmación del documento | Realidad verificada en código |
|---|---|---|
| `docs/ai-context/research/AUDIT_STATUS.md` | El evaluator siempre agrega "no ventas" al rationale | Ya corregido: lógica `has_sales_data` |
| `docs/ai-context/research/AUDIT_STATUS.md` | Umbral del worker de 100 caracteres | El umbral real es **75** caracteres |
| `docs/ai-context/research/AUDIT_STATUS.md` | Backend y frontend "PENDIENTE" | Ambos **existen**: `backend/` (FastAPI con auth, chat, conversations, files, jobs) y `frontend/` (React/Vite/TypeScript) |
| Memoria `RESEARCH_WORKFLOW_BASELINE.md` | Línea de base de tests 4/6 | La línea de base actual es **27/31** |

- Documentos de contexto con entradas desactualizadas: `docs/ai-context/research/AUDIT_STATUS.md`, `FINDINGS.md`, `EVALUATION_RESULTS.md`, `WORKER_FILTER_FIX.md`.
- Documentos de memoria leídos como contexto en esta sesión: `FASE_1_EXPERIMENTOS.md` (experimentos de umbral del worker — 5 umbrales × 4 proveedores — e historial del rationale del evaluator; evaluación end-to-end con 5 casos) y `RESEARCH_WORKFLOW_BASELINE.md` (línea de base con datos parcialmente desactualizados).

### 2.9 Entorno de ejecución — `VERIFIED`

- Los tests deben ejecutarse con `agent\.venv\Scripts\python.exe`.
- Con el Python del sistema fallan por `ModuleNotFoundError` (psycopg, fastapi).

### 2.10 Otros componentes identificados (solo a nivel de existencia/estructura)

> **ACTUALIZACIÓN 2026-12-18**: `search_provider.py` hoy construye el TrailSearch Adapter contra SearXNG (default `http://localhost:8081`) sin fallback; `llm_service.py` toma `OLLAMA_URL`/`OLLAMA_MODEL` de la config (defaults actualizados a la PC2, ver tabla de actualización); `database_service.py` recuperó `create_database_resources`.

- `agent/app/main.py`: app FastAPI con lifespan, pool de DB, grafos y routers.
- `agent/app/core/config.py`: Pydantic `BaseSettings`.
- `agent/app/services/llm_service.py`: HTTP POST a Ollama (`localhost:11434/api/chat`), timeout 120 s.
- `agent/app/services/database_service.py`: `psycopg3 ConnectionPool` + `PostgresSaver` (fallback `MemorySaver`).
- `agent/app/services/research/search_provider.py`: `TavilySearchProvider` y `DuckDuckGoSearchProvider`.
- `agent/app/schemas/research.py`: `ResearchRequest`, `ResearchResponse` (con campo `executive_summary: str`).
- `agent/app/tools/operation_registry.py`: **una sola operación implementada** (`remove_duplicates`).

---

## 3. Evidencias y archivos relacionados

| Archivo | Rol en los hallazgos |
|---|---|
| `agent/app/nodes/research/report.py` | Bug confirmado de retorno plano (2.1) |
| `agent/app/nodes/research/worker.py` | Filtrado, penalizaciones, `excluded_terms` (2.3) |
| `agent/app/nodes/research/planner.py` | Consultas hardcodeadas del área `problems` (2.4) |
| `agent/app/nodes/research/evaluator.py` | Scoring y rationale `has_sales_data` (2.5) |
| `agent/app/nodes/research/aggregator.py` | Dedup por URL y limitaciones (2.6) |
| `agent/app/graph/research/graph.py`, `state.py` | Flujo del grafo y estado (2.7) |
| `agent/app/api/routes/research.py` | Consumidor del bug: `result.get("report")` → `None` (2.1) |
| `agent/tests/research/test_research_graph.py` | Test fallido #1 (2.2) |
| `agent/tests/research/test_research_nodes.py` | Tests fallidos #2 y #3 (2.2) |
| `agent/tests/research/test_research_worker.py` | Test fallido #4 (2.2) |
| `agent/test_components.py`, `agent/eval_end_to_end.py`, `agent/run_real_research.py`, `agent/audit_metrics_real.py`, `agent/experiment_worker_threshold.py` | Consumidores del retorno plano de `generate_report()` (2.1) |
| `docs/ai-context/research/AUDIT_STATUS.md` | Documentación desactualizada (2.8) |
| [`docs/analysis/METRICS_DISCARDED_COUNTING.md`](docs/analysis/METRICS_DISCARDED_COUNTING.md) | Contexto de experimentos y línea de base, parcialmente desactualizado (2.8) |

---

## 4. Problemas confirmados

1. ~~Bug de producción en `generate_report()`~~ (**CORREGIDO 2026-12-18**): el retorno plano impide que el campo `report` del estado se complete; la API devuelve `None` y dos tests fallan con `KeyError`. **Estado actual**: `report.py` retorna `{"report": ..., "status": ...}`; condición de cierre por tests cumplida — suite re-correrda 2026-12-18 verde (150 passed / 34 skipped / 0 failed / 0 errors, ver 2.2 y tracker L18). Resta verificación puntual de los 5 scripts standalone (ver 2.1) si vuelven a usarse.
2. ~~Dos tests desactualizados~~ (**SUPERADOS 2026-12-18**): la línea de base que los citaba quedó substituida por la suite re-correrda verde (150 passed / 0 failed); los artefactos obsoletos CONSOLIDATED/RECONSTRUCTED/RECOVERED fueron eliminados con aprobación del usuario y la cobertura canónica (`test_research_execution_store.py` + variantes `_postgres`/`_restart_recovery` con guarda T9) pasa completa (ver 2.2 y tracker L18).
3. **Documentación desactualizada** (`VERIFIED`): `AUDIT_STATUS.md` y la memoria `RESEARCH_WORKFLOW_BASELINE.md` contienen afirmaciones que el código ya no cumple (umbral 100→75, "no ventas"→`has_sales_data`, backend/frontend "PENDIENTE"→existentes, 4/6→27/31).

---

## 5. Hipótesis pendientes

Las siguientes causas raíz del bajo rendimiento del área `problems` fueron identificadas a nivel de código (`VERIFIED` que existen), pero su **impacto causal no fue confirmado con experimentos** en esta sesión (`HYPOTHESIS`):

1. **Dominios no indexables en las consultas** (`HYPOTHESIS`): las 10 consultas del área `problems` apuntan a Twitter, Instagram y Facebook, que no son indexables por los proveedores de búsqueda.
2. **Penalización severa en `calculate_relevance()`** (`HYPOTHESIS`): hasta −6 puntos para evidencias del área `problems` (−2 sin término de problema, −3 sin término de segmento, −1 si no es `user_experience`).
3. **`excluded_terms` incluye términos necesarios** (`HYPOTHESIS`): el conjunto global contiene "problemas", "problema", "dificultades", que son términos clave para las consultas del área `problems`.
4. **Inconsistencia de umbrales** (`HYPOTHESIS`): `minimum_relevance` 2.5 para `problems` vs. 3.0 para el resto puede producir un filtrado inconsistente entre áreas.

> Nota: los experimentos documentados en [`docs/evaluations/FASE_1_EXPERIMENTOS.md`](docs/evaluations/FASE_1_EXPERIMENTOS.md) fueron leídos como contexto, pero **no se reprodujeron ni verificaron** en esta sesión.

---

## 6. Recomendaciones técnicas

Ordenadas por prioridad. Ninguna fue implementada.

1. ~~(Alta) Corregir `generate_report()`~~ **HECHA (2026-12-18)**: ya retorna `{"report": report, "status": status}`. Los 5 scripts standalone que consumían el dict plano quedaron sin ajustar; verificar su compatibilidad si vuelven a usarse.
2. **(Alta) Actualizar los 2 tests desactualizados**: el test del rationale del evaluator (debe esperar el texto actual de `has_sales_data`) y el fixture del worker (body >= 75 caracteres).
3. **(Media) Investigar el área `problems` con experimentos controlados** antes de modificar código del worker/planner: variar consultas, penalización, `excluded_terms` y umbral por separado, midiendo evidencias retenidas (hipótesis de la sección 5).
4. **(Media) Actualizar la documentación desactualizada**: `docs/ai-context/research/AUDIT_STATUS.md` y la memoria `RESEARCH_WORKFLOW_BASELINE.md`.
5. **(Baja) Estandarizar la ejecución de tests** documentando el uso de `agent\.venv\Scripts\python.exe`.

---

## 7. Aspectos NO investigados

Los siguientes aspectos **no fueron auditados** en esta sesión y no deben darse por conocidos:

- **`backend/`**: solo se confirmó su existencia (FastAPI con auth, chat, conversations, files, jobs). No se auditó código, rutas ni calidad.
- **`frontend/`**: solo se confirmó su existencia (React/Vite/TypeScript). No se auditó.
- **Planning graph** (segundo `StateGraph`, con tool calling de Ollama e `interrupt()` para human-in-the-loop): identificado en la arquitectura, pero **no auditado en profundidad**.
- **Comportamiento en vivo de `llm_service.py`** contra Ollama (`qwen3.5:9b`): solo se leyó el código; no se ejecutó ninguna llamada real en esta sesión.
- **Comportamiento en vivo de `database_service.py`** (pool psycopg3, `PostgresSaver`, fallback `MemorySaver`): solo lectura de código.
- **Comportamiento en vivo de `search_provider.py`** (Tavily/DuckDuckGo): solo lectura de código.
- **Contenido de archivos de resultados**: `audit_metrics_real_results.txt`, `agent/eval_output.txt`, `agent/real_research_after_fixes.txt`, `agent/real_research_diagnosis.txt` existen en el repo pero **no fueron analizados** en esta sesión.
- **`operation_registry.py`**: solo se verificó que existe una única operación (`remove_duplicates`); no se auditó su implementación ni su integración.
- **`main.py`, `config.py`, `schemas/research.py`**: descripciones a nivel de estructura; no se verificó línea por línea.
- **`IMPLEMENTATION_PLAN.md`**: no fue generado (entregable original interrumpido).

---

## 8. Decisiones técnicas (`DECISION`)

- **Ninguna decisión de implementación fue tomada en esta sesión.** El usuario detuvo la investigación y ordenó exclusivamente guardar los hallazgos existentes sin implementar cambios.
- La generación de `IMPLEMENTATION_PLAN.md` quedó **suspendida** por decisión del usuario (interrupción de la tarea).

---

*Generado el 2026-12-05 a partir de los hallazgos de la sesión de auditoría. No incluye información de inspecciones posteriores a la detención.*