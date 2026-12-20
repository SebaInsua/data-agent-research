# Auditoría Técnica — Research Workflow (`data-agent`)

**Fecha:** 2026-12-05 · **Alcance:** solo lectura (no se modificó código) · **Método:** inspección de código + ejecución de la suite de tests + `git diff` + contraste docs↔código.

Clasificación: **VERIFICADO** = comprobado por inspección/ejecución · **HIPÓTESIS** = plausible, sin confirmar.

---

## 1. Arquitectura y flujo real

**Grafo** (`agent/app/graph/research/graph.py`): LangGraph `StateGraph` con dispatch paralelo vía `Send`:

```
START → research_planner → [Send × 3 áreas] → research_worker (paralelo)
      → aggregate_evidence → evaluate_opportunity → generate_report → END
```

Checkpointer: `MemorySaver` (tests y fallback de módulo en `main.py`) o PostgreSQL (lifespan de producción).

**Estado** (`agent/app/graph/research/state.py`): `ResearchState` TypedDict con reducers:

| Campo | Reducer | Comportamiento |
|---|---|---|
| `evidence` | `merge_evidence` | dedup global por URL normalizada (strip `#fragment`, rstrip `/`, lowercase) |
| `discarded` | `merge_counts` | suma de conteos por categoría entre workers |
| `errors` | `operator.add` | concatena |
| `limitations` | **ninguno** | ⚠️ último escritor gana |
| `report` | — | ⚠️ campo muerto: ningún nodo lo pobla |

**Flujo por etapa:**

1. **Planner** (`planner.py`): 3 áreas fijas (`demand`, `competitors`, `problems`) con queries hardcodeadas (5+5+11 = 21). Sin LLM, sin personalización según el input.
2. **Worker** (`worker.py`): por query, proveedor de búsqueda — Tavily si hay `TAVILY_API_KEY`, si no **DuckDuckGo (default real)**. Pipeline por resultado: largo ≥75 chars (`:452`) → dominio válido → dedup URL → límite 3/dominio (`:475`) → clasificación de fuente/tipo → scoring de relevancia con penalizaciones (`:406` −2, `:409` −3, `:411` −1) → umbral mínimo 2.5 para `problems` vs 3.0 resto (`:495-496`) → geografía → confianza. Descartes en 5 categorías.
3. **Aggregator** (`aggregator.py`): re-deduplica por URL (redundante con el reducer) y genera `limitations` por áreas vacías/bajas (`:15`, `:45`).
4. **Evaluator** (`evaluator.py`): score por área = `coverage×0.4 + quality×0.6`; coverage = `(count×0.5 + domains×0.5, cap 10)`; quality = `avg_confidence×7 + geo_ratio×3`. Crea su **propia** lista de `limitations` (`:22`, `:140`).
5. **Report** (`report.py`): plantilla con status (`insufficient_evidence` / `completed_with_warnings` / `completed`), dedup de limitations vía `dict.fromkeys`.

**Distribución entre workers:** cada worker procesa un área completa en paralelo; los reducers consolidan evidencia (dedup por URL) y descartes (suma). El conteo de evidencia que ve el evaluator/aggregator es **global post-merge**, no por worker.

---

## 2. Hallazgos demostrados (VERIFICADOS)

### F1 — CRÍTICO: la API nunca devuelve el reporte
El cambio **sin commitear** en `report.py` reemplazó `return {"report": report, "status": status}` por `return report` (dict plano). La ruta `agent/app/api/routes/research.py:18` hace `result.get("report")` → **`None` siempre**. Confirmado por ejecución: `KeyError: 'report'` en `test_research_graph.py:38` y `test_research_nodes.py:46`. El sistema completo (worker→report) funciona, pero **el contrato HTTP está roto**.

### F2 — CRÍTICO: `limitations` del aggregator se pierde
`limitations` no tiene reducer (`state.py`). El aggregator escribe las suyas (`aggregator.py:45`), pero el evaluator retorna una lista nueva (`evaluator.py:140`) que **sobrescribe** la anterior. El reporte final solo contiene las limitations del evaluator (incluida la disclaimer genérica sobre demanda comercial), ocultando los avisos del aggregator (áreas vacías, evidencia baja, descartes masivos).

### F3 — ALTO: 4 de 7 tests fallan; documentación desactualizada
Ejecución actual (`pytest tests/research/`): **4 failed, 3 passed**.

| Test | Fallo | Causa raíz |
|---|---|---|
| `test_research_graph_runs_all_workers_and_builds_report` | `KeyError: 'report'` | F1 |
| `test_report_marks_empty_research_as_insufficient` | `KeyError: 'report'` | F1 |
| `test_evaluator_scores_evidence_coverage_not_sales` | espera `"no ventas"` en rationale (`test_research_nodes.py:38`); el código genera *"No se encontraron datos comerciales."* | cambio sin commitear en `evaluator.py` |
| `test_worker_normalizes_search_results` | `assert 0 == 1` — body del FakeProvider (20 chars) < umbral 75 | `worker.py:452`, cambiado de 100→75 sin commitear |

Además, `docs/ai-context/research/AUDIT_STATUS.md` declara "4/6 tests passing" y umbral de 100 chars: **ambos datos están viejos** (son 7 tests y el umbral es 75). `FINDINGS.md` también referencia 100 chars. La documentación describe DuckDuckGo como "fallback" cuando es el **default** sin credenciales.

### F4 — ALTO: el área `problems` está estructuralmente desfavorecida
Tres mecanismos verificados se combinan contra el área de mayor valor comercial (dolor de mercado):
- Penalizaciones de hasta **−6**: −2 sin términos de problema (`worker.py:406`), −3 sin términos de segmento (`:409`), −1 si no es `user_experience` (`:411`).
- `excluded_terms` incluye **"problemas", "problema", "dificultades"** — los términos centrales de las propias queries de esa área.
- El cambio **sin commitear** en `planner.py` (Experimento #1) movió 7 de 11 queries de `problems` hacia twitter/instagram/facebook/emprendedores.com — dominios que DuckDuckGo indexa mal (causa raíz ya documentada en la memoria de baseline). **El experimento actual empeora el área bajo el proveedor default.**

### F5 — MEDIO: desajuste schema↔salida
`ResearchReport` (Pydantic) no incluye `discarded` ni `discarded_count`; `ResearchScore` no incluye `domains_count`. El reporte emite métricas que el schema de respuesta no puede representar.

### F6 — MEDIO: `_PROVIDER` global de módulo
`worker.py:12` inicializa el proveedor **en tiempo de import**, no lazy. La elección queda fijada al arranque del proceso; sin inyección por request ni retry/fallback por query (un fallo de proveedor pierde todos los resultados de esa query).

### F7 — Observaciones menores
- El dedup del aggregator es redundante con `merge_evidence` (inofensivo, pero indica ambigüedad sobre dónde vive la deduplicación).
- El evaluator siempre agrega la limitation genérica de "no demanda comercial", independientemente del contenido.
- El campo `report` en el estado es muerto (ningún nodo lo escribe; los cambios de `report.py` retornan claves planas que no aterrizan bajo `"report"`).
- El workflow **no usa LLM** pese a que `config.py` define `OLLAMA_URL`/`OLLAMA_MODEL`: planner hardcodeado, evaluator formulaico, report plantilla.

---

## 3. Hipótesis pendientes de verificar

| # | Hipótesis | Cómo verificarla |
|---|---|---|
| H1 | Con DuckDuckGo default y las queries actuales, `problems` acumula ~0 evidencia en corridas reales | E2E con `run_real_research.py` (E1 abajo) |
| H2 | El umbral 100→75 solo se validó contra providers sintéticos; impacto real no medido | A/B con queries reales (E5) |
| H3 | El frontend consume la respuesta `/research` esperando un objeto `report` → también roto por F1 | Inspección de `frontend/` |
| H4 | La normalización de URL del reducer puede fusionar páginas distintas o no fusionar `www`/`http`↔`https` | Fuzz de variantes (E8) |
| H5 | La clasificación geográfica está mal calibrada para contenido en español (mercado argentino) | Muestra de evidencias con `geo_match` |
| H6 | El fallback de módulo en `main.py` puede enmascarar fallos del checkpointer PostgreSQL en algunos despliegues | Revisar orden de inicialización + logs |

---

## 4. Problemas por gravedad e impacto

| Gravedad | Problema | Impacto |
|---|---|---|
| **CRÍTICO** | F1: API devuelve `report=None` | El producto no funciona end-to-end por HTTP; todo cliente recibe vacío |
| **CRÍTICO** | F2: `limitations` del aggregator sobrescritas | Pérdida de trazabilidad/transparente de la investigación |
| **ALTO** | F3: 4/7 tests fallan + docs viejos | Sin red de seguridad ante regresiones; decisiones sobre datos falsos |
| **ALTO** | F4: área `problems` desfavorecida + experimento actual contraproducente | La señal de mayor valor comercial (pain points) es la más débil |
| **MEDIO** | F5: métricas de descartes invisibles en el schema | El consumidor de la API no puede auditar calidad del funil |
| **MEDIO** | F6: proveedor global, sin retry | Fragilidad operativa; DuckDuckGo sin fallback si falla |
| **BAJO** | F7: dedup redundante, limitation genérica, campo muerto, LLM no usado | Deuda técnica / confusión conceptual |

---

## 5. Experimentos propuestos

1. **E1 — Baseline E2E actual**: correr `agent/run_real_research.py` con DuckDuckGo; capturar evidencia por área, descartes por categoría y limitations que sobreviven al reporte. Confirma/refuta H1 y cuantifica F4.
2. **E2 — Test de contrato API**: `TestClient` + `POST /research` → asertar presencia de `report`. Reproduce F1 de forma determinista y queda como guard.
3. **E3 — Trazabilidad de limitations**: test unitario que exija que las limitations del aggregator aparezcan en el reporte final (falla hoy → prueba F2).
4. **E4 — Auditoría de indexabilidad del planner**: para cada una de las 21 queries, contar resultados por proveedor (Tavily vs DuckDuckGo). Valida la causa raíz "dominios no indexables" y guía el reescritor de queries.
5. **E5 — A/B de umbral real**: 50/75/100/150 sobre queries reales (no sintéticas), midiendo volumen de evidencia y score downstream. Resuelve H2.
6. **E6 — Ablación de `excluded_terms`**: quitar términos de problema de la lista solo para el área `problems`; medir delta de evidencia. Aísla la auto-sabotaje de F4.
7. **E7 — Sensibilidad de penalizaciones**: correr `problems` con penalizaciones desactivadas; cuántos resultados pasan el umbral 2.5.
8. **E8 — Fuzz de normalización de URL**: variantes (`www.`, `http/https`, slash final, query params) contra `merge_evidence`; medir fusiones falsas y no fusiones. Resuelve H4.

---

## 6. Evaluación general de calidad y madurez

**Arquitectura:** el esqueleto es razonable (LangGraph, reducers, workers paralelos, métricas de descarte), pero los **contratos entre nodos están incompletos**: la forma del reporte, la clave `report` en el estado, el campo `limitations` sin reducer y el schema Pydantic no coinciden entre sí.

**Correctitud:** dos bugs críticos de integración (F1, F2) y 57% de la suite fallando. Las regresiones de F1 y del rationale del evaluator son **cambios sin commitear** en el working tree — es decir, el estado actual es peor que HEAD, donde `report.py` devolvía la forma correcta.

**Observabilidad:** las métricas de descartes existen y se contabilizan bien en los reducers, pero se pierden en la frontera de la API (F5) y las limitations se pierden a mitad de camino (F2).

**Documentación:** desactualizada en números clave (tests, umbral, rol de DuckDuckGo). No puede usarse como fuente de verdad sin verificación.

**Madurez: prototipo experimental** (consistente con `PROJECT_OVERVIEW.md`). **No apto para producción** en descubrimiento de oportunidades comerciales: el área `problems` —la señal más valiosa para productos digitales— es el eslabón más débil, y la API no devuelve el reporte en absoluto.

**Ruta de recuperación sugerida** (ordenada por relación esfuerzo/impacto):
1. Restaurar `return {"report": report, "status": status}` en `report.py` (1 línea → arregla F1 + 2 tests).
2. Agregar reducer a `limitations` (o que el evaluator lea y extienda las existentes) → arregla F2.
3. Sincronizar tests y docs con el código actual (umbral 75, rationale, 7 tests).
4. Recién después, atacar el problema de fondo: estrategia de búsqueda para `problems` (E4/E6/E7).