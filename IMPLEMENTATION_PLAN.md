# IMPLEMENTATION_PLAN.md — Plan de implementación del Research Workflow

**Proyecto**: Data Agent v1
**Fecha**: 2026-12-05
**Fuente**: `AUDIT_FINDINGS.md` (auditoría del 2026-12-05) + re-verificación de código en esta sesión.
**Estado**: PROPUESTA. Ningún cambio de código fue autorizado ni implementado. Según `QWEN.md`, toda implementación requiere autorización explícita del usuario.

**Convención de clasificación** (según `QWEN.md`): `VERIFIED` / `HYPOTHESIS` / `DECISION`.

---

## 0. Corrección de datos respecto a `AUDIT_FINDINGS.md`

- **`VERIFIED` — Conteo de consumidores de `generate_report()`**: la sección 2.1 de `AUDIT_FINDINGS.md` lista 5 scripts standalone como consumidores del retorno plano. La re-verificación de esta sesión (lectura de imports y call sites) confirma que **solo 3 scripts** llaman a `generate_report()` directamente:
  1. `agent/test_components.py` (~línea 389)
  2. `agent/eval_end_to_end.py` (5 call sites: líneas ~147, 425, 641, 806, 1021)
  3. `agent/run_real_research.py` (~línea 186)

  `agent/audit_metrics_real.py` y `agent/experiment_worker_threshold.py` **no** importan ni llaman `generate_report()` (el primero ejecuta planner/worker/aggregator directamente; el segundo define sus propios `FakeProvider`). El plan usa el conteo corregido (3 scripts, 7 call sites).

---

## 1. Fase 1 — Prioridad ALTA: bug de producción y tests obsoletos

### 1.1 Corregir el retorno de `generate_report()` — `VERIFIED`

- **Archivo**: `agent/app/nodes/research/report.py`
- **Problema**: la función construye el dict `report` y termina con `return report` (dict plano). LangGraph fusiona ese dict en el estado, pero el campo `report` del estado nunca se completa. Consecuencias verificadas:
  - `agent/app/api/routes/research.py` (POST `/research/run`) usa `result.get("report")` → `None`. **Bug de producción real.**
  - `agent/tests/research/test_research_graph.py::test_research_graph_runs_all_workers_and_builds_report` → `KeyError: 'report'`.
  - `agent/tests/research/test_research_nodes.py::test_report_marks_empty_research_as_insufficient` → `KeyError: 'report'`.
- **Cambio propuesto** (una línea, al final de `generate_report`):

  ```python
  # Actual
  return report

  # Corregido
  return {"report": report, "status": status}
  ```

- **Efecto esperado**: el campo `report` del estado se completa; la API devuelve el reporte en lugar de `None`; los 2 tests con `KeyError` pasan sin modificación (ya esperan el contrato envuelto: `result["report"]["status"]`, `result["report"]["evidence_count"]`).

### 1.2 Actualizar los 3 scripts standalone consumidores — `VERIFIED`

Los 3 scripts acceden al dict plano (`report.get('status')`, `report.get('executive_summary')`, etc.) y **se romperían** con el cambio 1.1. Opciones:

- **Opción A (recomendada)**: actualizar los call sites para usar el contrato envuelto. Patrón en los 7 call sites:

  ```python
  # Actual
  report = generate_report(state)

  # Corregido
  result = generate_report(state)
  report = result["report"]
  # y donde se usaba report.get('status') puede usarse result["status"] o report["status"]
  ```

  - `agent/test_components.py`: ~línea 389 (1 call site).
  - `agent/eval_end_to_end.py`: líneas ~147, 425, 641, 806, 1021 (5 call sites).
  - `agent/run_real_research.py`: ~línea 186 (1 call site; usa `report.get('status')` y `report.get('executive_summary')`).
- **Opción B**: capa de compatibilidad (p. ej., que `generate_report` retorne un dict que sea a la vez plano y envuelto). Descartada: introduce contrato ambiguo y oculta el bug en lugar de corregirlo.

### 1.3 Actualizar los 2 tests obsoletos — `VERIFIED`

1. **`agent/tests/research/test_research_nodes.py::test_evaluator_scores_evidence_coverage_not_sales`**
   - Assertion desactualizada: `assert "no ventas" in demand["rationale"]`. El evaluator ya no emite "no ventas"; con evidencia sin tipo `commercial` emite `"No se encontraron datos comerciales."` (lógica `has_sales_data` en `evaluator.py`).
   - Cambio propuesto: `assert demand["rationale"] == "No se encontraron datos comerciales."` (o `"datos comerciales" in demand["rationale"]`).
2. **`agent/tests/research/test_research_worker.py::test_worker_normalizes_search_results`**
   - Fixture desactualizado: `FakeProvider.search` devuelve `body="A short source snippet"` (22 chars), por debajo del mínimo real de **75 chars** → el resultado es filtrado y `assert len(result["evidence"]) == 1` falla (`0 == 1`).
   - Cambio propuesto: reemplazar el body por uno de **≥ 75 caracteres**.
   - **Precaución** (`HYPOTHESIS`): además del largo, el worker aplica `minimum_relevance` (3.0 para el área `demand` del fixture). El body nuevo debe además contener términos que le den relevancia suficiente para superar el umbral. El implementador debe verificar ejecutando el test, no solo contando caracteres.

### 1.4 Verificación de la Fase 1

- Ejecutar la suite completa **desde el directorio `agent/`** con el venv del proyecto (`VERIFIED`: con el Python del sistema falla por `ModuleNotFoundError` de psycopg/fastapi):

  ```
  cd agent
  .venv\Scripts\python.exe -m pytest tests -q
  ```

- **Criterio de éxito**: 31/31 tests pasan (línea de base actual: 27/31, 4 fallos con causas identificadas en 1.1–1.3).
- **Regresión adicional recomendada**: una llamada manual a `POST /research/run` (o un test de ruta) que confirme que el response ya no trae `report: null`.

---

## 2. Fase 2 — Prioridad MEDIA: investigar el área `problems` y actualizar documentación

### 2.1 Experimentos controlados sobre el área `problems` — `HYPOTHESIS`

El bajo rendimiento del área `problems` tiene 4 causas candidatas identificadas a nivel de código (`AUDIT_FINDINGS.md` §5). **No se debe modificar código del worker/planner antes de confirmar la causa con experimentos.** Protocolo propuesto (una variable por experimento, midiendo evidencias retenidas por área):

| # | Hipótesis | Experimento propuesto | Métrica |
|---|---|---|---|
| 1 | Las 10 consultas del área apuntan a dominios no indexables (Twitter, Instagram, Facebook) | Variantes de consultas sin esos dominios (Reddit, foros, reseñas) | Evidencias retenidas por área |
| 2 | Penalización de hasta −6 en `calculate_relevance()` para `problems` | Desactivar/atonalizar cada penalización por separado | Evidencias retenidas y score promedio |
| 3 | `excluded_terms` incluye "problemas", "problema", "dificultades" (términos clave del área) | Quitar esos términos del conjunto global (o excluirlos solo para el área `problems`) | Evidencias retenidas; falsos positivos introducidos |
| 4 | Umbral inconsistente: 2.5 (`problems`) vs 3.0 (resto) | Uniformizar umbrales y medir | Evidencias retenidas por área |

- Instrumentación disponible: `agent/audit_metrics_real.py` (métricas de contabilización por área) y `agent/experiment_worker_threshold.py` (patrón de experimentos con `FakeProvider`). Los resultados deben guardarse bajo `memory/` o `docs/ai-context/research/` con clasificación `VERIFIED`/`HYPOTHESIS`.
- Los experimentos de umbral ya documentados en `memory/FASE_1_EXPERIMENTOS.md` **no se reprodujeron** en la auditoría; pueden reutilizarse como punto de partida, no como evidencia vigente.

### 2.2 Actualizar documentación desactualizada — `VERIFIED`

Correcciones puntuales confirmadas en código:

| Documento | Corrección |
|---|---|
| `docs/ai-context/research/AUDIT_STATUS.md` | Umbral del worker: 100 → **75** caracteres; rationale del evaluator: "no ventas" → lógica `has_sales_data`; backend/frontend: "PENDIENTE" → **existentes** (`backend/` FastAPI, `frontend/` React/Vite) |
| `memory/RESEARCH_WORKFLOW_BASELINE.md` | Línea de base de tests: 4/6 → **27/31** (y a 31/31 tras Fase 1) |
| `docs/ai-context/research/FINDINGS.md`, `EVALUATION_RESULTS.md`, `WORKER_FILTER_FIX.md` | Revisar entradas desactualizadas identificadas en `AUDIT_FINDINGS.md` §2.8 |
| `AUDIT_FINDINGS.md` §2.1/§6.1 | Corregir el conteo de consumidores standalone: 5 → **3** (ver sección 0 de este plan) |

Además, según `QWEN.md`: actualizar `docs/ai-context/research/AUDIT_STATUS.md` al finalizar cada tarea del Research Workflow y crear resumen de sesión en `memory/` si hay conclusiones relevantes.

---

## 3. Fase 3 — Prioridad BAJA: estandarizar ejecución de tests

- Documentar en `README.md` (o en `docs/ai-context/`) que los tests deben ejecutarse con `agent\.venv\Scripts\python.exe` desde el directorio `agent/` (`VERIFIED`: el Python del sistema falla por dependencias faltantes).
- Incluir el comando exacto y el criterio de línea de base (31/31 tras Fase 1).

---

## 4. Orden de ejecución y dependencias

```
1.1 (fix report.py) ──> 1.2 (scripts) ──> 1.3 (tests) ──> 1.4 (verificación 31/31)
                                                              │
2.1 (experimentos problems) ──> cambios de código SOLO si hipótesis confirmada
2.2 (docs) ── puede hacerse en paralelo; refleja el estado final de 1.x
3.1 (docs de tests) ── independiente
```

- 1.1 y 1.2 deben aplicarse **juntos** (mismo cambio de contrato); aplicar 1.1 sin 1.2 rompe los 3 scripts, aplicar 1.2 sin 1.1 no tiene efecto.
- 1.3 es independiente del contrato pero necesaria para llegar a 31/31.

## 5. Criterios de aceptación globales

1. Suite de tests: **31/31** con `agent\.venv\Scripts\python.exe -m pytest tests -q` desde `agent/`.
2. `POST /research/run` devuelve un `report` no nulo (verificación manual o test de ruta).
3. Los 3 scripts standalone siguen funcionando con el nuevo contrato.
4. Documentación de `docs/ai-context/` y `memory/` sin afirmaciones contradichas por el código.
5. Ningún cambio de código del worker/planner/evaluator sin experimento que confirme la hipótesis correspondiente.

## 6. Riesgos

- **Riesgo medio**: los scripts standalone (`eval_end_to_end.py` con 5 call sites) pueden tener usos indirectos del dict no cubiertos por el patrón simple de la sección 1.2; revisar cada call site completo antes de editar.
- **Riesgo bajo**: el fixture del worker (1.3) puede requerir más de un body largo para pasar el filtro de relevancia; iterar con el test como oráculo.
- **Fuera de alcance**: `backend/`, `frontend/`, planning graph y comportamientos en vivo (Ollama, DB, search providers) no fueron auditados (`AUDIT_FINDINGS.md` §7); este plan no los cubre.

---

*Generado el 2026-12-05 a partir de `AUDIT_FINDINGS.md` y de la re-verificación de código de esta sesión. Este documento es una propuesta: su implementación requiere autorización explícita del usuario.*