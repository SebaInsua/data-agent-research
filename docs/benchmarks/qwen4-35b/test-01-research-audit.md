# Informe de Auditoría Técnica — Research Workflow

**Fecha:** 2026-12-05 · **Modo:** solo lectura (no se modificó ningún archivo) · **Alcance:** `agent/app/nodes/research/`, `agent/app/graph/research/`, tests, documentación en `docs/ai-context/` y `memory/`.

---

## 1. Arquitectura real (VERIFIED)

El flujo es un grafo LangGraph lineal con paralelismo fan-out/fan-in:

```
planner → dispatch_research ──Send()──▶ research_worker (×3 áreas)
              ▲ merge_evidence / merge_counts (reducers en state.py)
              └──▶ aggregate_evidence → evaluate_opportunity → generate_report → END
```

- **Planner** (`planner.py`): determinista, sin LLM. Genera queries hardcodeadas para 3 áreas (`demand`, `competitors`, `problems`) con locale geográfico y contexto de idioma.
- **Worker** (`worker.py`, ~600 líneas): pipeline por resultado — filtro de datos mínimos (línea 452, umbral **75** chars), dedup interno (`seen_urls`, normalización `scheme://domain+path`), límite de 3 resultados/dominio, clasificación (`classify_source_type` → `classify_evidence_type` → `classify_geographic_relevance`), scoring heurístico (`calculate_relevance`, `calculate_confidence`) y umbral mínimo de relevancia (2.5 para `problems`, 3.0 resto, líneas 494-497).
- **Evaluator** (`evaluator.py`): por criterio calcula `coverage_score` (cantidad + diversidad de dominios, 40%) y `quality_score` (confianza promedio ×7 + ratio geográfico ×3, 60%). Genera `rationale` condicional según `has_sales_data`.
- **Report** (`report.py`): construye el dict de reporte y **lo retorna directamente** (línea 70) — ver hallazgo crítico.
- **Estado** (`state.py`): `ResearchState` TypedDict con `report: dict[str, Any]` (línea 48) y reducers `merge_evidence` (dedup por `url.split("#",1)[0].rstrip("/").lower()`) y `merge_counts`.

---

## 2. Hallazgos verificados (por severidad)

### 🔴 CRÍTICO-1 — Contrato roto en `report.py` (bug de runtime, no solo tests)

- **`report.py:70`**: `return report` retorna el dict plano. LangGraph mergea esas claves en el estado (`research_id`, `status`, etc.), pero **la clave `report` nunca se pobla**.
- **Consumidor confirmado**: `agent/app/api/routes/research.py:18` hace `report=result.get("report")` → devuelve `None` silenciosamente. El endpoint `/run` responde con `report: null` siempre.
- **Evidencia de tests**: `test_research_graph_runs_all_workers_and_builds_report` y `test_report_marks_empty_research_as_insufficient` fallan con `KeyError: 'report'`.
- **Corrección**: `return {"report": report, "status": status}` (o similar), alineado con `ResearchState`.

### 🟠 ALTO-1 — Documentación contradicha por el código (3 de 8 findings obsoletos)

| Finding | Documentación dice | Código dice |
|---|---|---|
| AUDIT_STATUS #8 / FINDINGS | Umbral de worker = 100 chars | `worker.py:452` → **75** (cambio confirmado en `git diff`) |
| AUDIT_STATUS #5 | Evaluator "siempre agrega 'no ventas'" | `evaluator.py:78-93` → rationale **condicional** según `has_sales_data` |
| AUDIT_STATUS #6 | "No existe campo `has_sales_data`" | `evaluator.py:78-79` → existe como proxy: `evidence_type == "commercial"` |

La documentación no se actualizó tras los experimentos de Fase 1 (`memory/project/FASE_1_EXPERIMENTOS.md` los documenta, pero `AUDIT_STATUS.md`/`FINDINGS.md` quedaron desactualizados).

### 🟠 ALTO-2 — Proxy `has_sales_data` demasiado amplio

- `worker.py:265-270`: `classify_evidence_type` retorna `"commercial"` para `commercial_provider` **y** `promotional_or_seo`.
- `worker.py:281-282`: también retorna `"commercial"` para `marketplace_or_competitor` (MercadoLibre, Etsy, Gumroad…).
- Consecuencia: una página de competencia o SEO activa el rationale "Se encontraron datos comerciales" en el evaluator, cuando no hay dato de ventas real. El mensaje es engañoso para el usuario final.

### 🟠 ALTO-3 — Deduplicación dual inconsistente (3 normalizaciones distintas)

1. **Worker** (`worker.py:465-469`): `scheme://domain + path.rstrip('/')` — conserva esquema y case.
2. **Reducer de estado** (`state.py:7-13`): `url.split("#",1)[0].rstrip("/").lower()`.
3. **Aggregator** (`aggregator.py`): misma normalización que el reducer.

Efecto: URLs que el worker considera únicas pueden colapsar en el reducer (o viceversa), y los contadores `discarded` no reconcilian con la evidencia final. No hay una función de normalización única compartida.

### 🟡 MEDIO-1 — Área `problems` sistémicamente débil

Tres factores se combinan:

1. **Queries no indexables** (`planner.py:38-60`): 5 de 10 queries apuntan a Twitter/Instagram/Facebook (contenido no indexable por buscadores web) y 1 a un foro de nicho (`emprendedores.com`). Las frases de dolor entre comillas (`"no sé cómo"…`) tienen cobertura de búsqueda muy baja.
2. **Penalizaciones duras** (`worker.py:400-411`): en `problems`, hasta **−6 puntos** (−2 sin PROBLEM_PATTERN, −3 sin SEGMENT_PATTERN, −1 si no es `user_experience`), contra un umbral mínimo de 2.5.
3. **`excluded_terms` contraproducentes** (`worker.py:354-359`): se excluyen `problemas`, `problema`, `dificultades` de `query_terms` — exactamente los términos que definen el área. Si los términos restantes no matchean, `query_score < 1.0` → **return 0 inmediato** (`worker.py:377-378`).

### 🟡 MEDIO-2 — Regresión de tests: 4/7 fallando vs. baseline 4/6

- **Ahora**: 3 pasan / 4 fallan (42.9%). **Baseline documentado**: 4/6 (66.7%).
- Los 4 fallos son derivados de cambios sin commitear que no actualizaron tests/fixtures:
  1. `KeyError: 'report'` ×2 → CRÍTICO-1.
  2. `test_evaluator_scores_evidence_coverage_not_sales`: espera `'no ventas'` en el rationale; el código ahora dice "No se encontraron datos comerciales" → test desactualizado.
  3. `test_worker_normalizes_search_results`: el snippet del FakeProvider (~21 chars) es filtrado por el umbral 75 → fixture desactualizado.

### 🟡 MEDIO-3 — Cambios experimentales sin commitear

`git status` muestra 4 archivos modificados sin commit (`worker.py`, `planner.py`, `evaluator.py`, `report.py`) más ~15 archivos sin trackear (scripts de experimento, resultados). No hay trazabilidad de qué experimento produjo qué cambio; el riesgo de pérdida o regresión silenciosa es alto.

---

## 3. Hipótesis pendientes (no verificadas)

- **H1**: El cambio `return report` en `report.py` pudo ser intencional (¿el backend esperaba las claves mergeadas?). **Refutado parcialmente**: `routes/research.py:18` lee `result.get("report")`, así que el contrato actual pierde el reporte. Queda pendiente verificar si algún otro consumidor (frontend) depende de la forma actual.
- **H2**: El área `problems` produce ~0 evidencias en ejecuciones reales con el planner actual (queries no indexables + penalizaciones). No se ejecutó una investigación real en esta auditoría; los experimentos previos (`real_research_diagnosis.txt`) sugieren rendimiento bajo pero no cuantifican yield por query.
- **H3**: La deduplicación dual puede estar descartando evidencia válida entre workers paralelos (el reducer colapsa URLs que difieren en esquema/case). Faltan métricas que comparen `len(evidence)` pre/post reducer vs. suma de `discarded`.
- **H4**: `classify_geographic_relevance` puede sub-contar `target_market` porque exige expresiones explícitas (`en Argentina`, `ars`, etc.); contenido genuinamente argentino sin esas frases cae en `unknown` y penaliza el `quality_score` del evaluator.

---

## 4. Experimentos propuestos

1. **Fix + verificación del contrato de reporte** (prioridad 1): restaurar `{"report": ..., "status": ...}` y correr los 2 tests de grafo. Criterio de éxito: 0 `KeyError`.
2. **Yield por query en `problems`**: ejecutar `run_real_research.py` instrumentado, contar evidencias por query individual. Criterio: identificar qué queries aportan 0 resultados de forma sistemática.
3. **A/B de queries del área `problems`**: grupo actual (twitter/instagram/foros) vs. grupo alternativo (foros indexables, noticias, `site:reddit.com` con subreddits de nicho, frases de dolor en Google). Métrica: evidencias válidas por query y calidad (confianza).
4. **Sensibilidad del umbral mínimo en `problems`**: correr 2.0 / 2.5 / 3.0 sobre el mismo corpus y medir yield vs. calidad media. Justificar el valor con datos, no con intuición.
5. **Auditoría manual del proxy `has_sales_data`**: muestrear 20 evidencias clasificadas como `commercial` y clasificarlas manualmente (¿dato de ventas real, marketplace, SEO?). Métrica: precisión del proxy.
6. **Reconciliación de dedup**: log de URLs descartadas por cada capa (worker vs. reducer vs. aggregator) en una corrida real; cuantificar colapso entre normalizaciones.

---

## 5. Evaluación de madurez general

| Dimensión | Estado | Nota |
|---|---|---|
| Arquitectura del grafo | Sólida: fan-out/fan-in con reducers, checkpointer, separación de nodos clara | 7/10 |
| Tests | 3/7 pasando; regresión vs. baseline; fixtures desactualizados | 3/10 |
| Documentación | 3 de 8 findings obsoletos; experimentos documentados solo en `memory/` | 4/10 |
| Trazabilidad de cambios | Cambios experimentales sin commitear, sin trazabilidad experimento→cambio | 2/10 |
| Funcionalidad end-to-end | **Rota**: el endpoint `/run` pierde el reporte (CRÍTICO-1) | 2/10 |
| Calidad del scoring heurístico | Razonable en `demand`/`competitors`; `problems` estructuralmente débil | 5/10 |

**Conclusión**: el proyecto está en etapa de **prototipo con regresión activa**. La arquitectura es buena, pero los cambios experimentales de Fase 1 se aplicaron sin actualizar tests, documentación ni contratos, y dejaron un bug de runtime crítico (reporte perdido en la API). Antes de cualquier nueva experimentación: (1) fix de `report.py`, (2) actualización de fixtures/tests, (3) sincronización de `AUDIT_STATUS.md`/`FINDINGS.md`, (4) commit con trazabilidad.

---

*Clasificación: todos los hallazgos de la sección 2 son `VERIFIED` (inspección de código + ejecución de tests). Las hipótesis de la sección 3 son `HYPOTHESIS`. No se modificó ningún archivo, conforme a las restricciones de la auditoría.*