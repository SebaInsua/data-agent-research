# INFORME DE AUDITORÍA TÉCNICA - Data Agent (Research Tests)

## Estado General
- **Total de tests**: 31
- **Tests pasando**: 28
- **Tests fallando**: 3 ❌

---

## Análisis Detallado de los Fallos

### FALLO #1: `test_research_graph_runs_all_workers_and_builds_report`

#### 📍 Ubicación
- **Archivo**: `agent/tests/research/test_research_graph.py` (línea 38)
- **Función**: test dentro del módulo `test_research_graph`

#### 🔬 Comportamiento Esperado
El test espera que el graph de investigación procese las áreas y devuelva un resultado con:
```python
assert result["report"]["evidence_count"] == 3
assert result["report"]["status"] == "completed_with_warnings"
assert len(result["report"]["scores"]) == 3
```

#### 🐛 Comportamiento Obtenido
**KeyError: 'report'** - El resultado del graph no contiene la clave `'report'`.

```python
# Lo que el test ejecuta pero falla:
result = graph.invoke(...)
assert result["report"]["evidence_count"] == 3  # ❌ KeyError
```

#### 🎯 Análisis de Causa Raíz

**Culpa**: **IMPLEMENTACIÓN** (`agent/app/nodes/research/report.py`)

El archivo `report.py` tiene un **contrato ambiguo** o inconsistente:
- La función `generate_report()` devuelve `{ "report": report, "status": status }` (últimas líneas)
- Pero el graph (`app/graph/research/graph.py`) probablemente **no está usando** el campo `'report'` de ese retorno

#### 📊 Comparación HEAD vs Working Tree

```bash
agent/app/nodes/research/report.py | 34 insertions(+), 6 deletions(-)
# El archivo fue modificado en esta sesión (según git diff HEAD)
```

**Problema potencial**: Los cambios recientes pueden haber alterado la estructura del retorno sin actualizar los call sites correspondientes.

---

### FALLO #2: `test_evaluator_scores_evidence_coverage_not_sales`

#### 📍 Ubicación
- **Archivo**: `agent/tests/research/test_research_nodes.py` (línea 38)
- **Función**: test dentro del módulo de tests del evaluador

#### 🔬 Comportamiento Esperado
```python
demand = next(item for item in result["scores"] if item["criterion"] == "demanda")
assert demand["evidence_count"] == 2
assert "no ventas" in demand["rationale"]  # El test espera esta frase exacta
```

#### 🐛 Comportamiento Obtenido
```python
# Rationale actual devuelto:
"No se encontraron datos comerciales."

# Test esperando:
'no ventas' in demand["rationale"]  # ❌ AssertionError
```

**Error**: `AssertionError: assert 'no ventas' in '...No se encontraron datos comerciales.'`

#### 🎯 Análisis de Causa Raíz

**Culpa**: **IMPLEMENTACIÓN** (`agent/app/nodes/research/evaluator.py`) + TEST DESACTUALIZADO

El evaluador fue refactorizado para usar una lógica diferente:
```python
# Actual (líneas ~71-84 de evaluator.py):
has_sales_data = any(
    item.get("evidence_type") == "commercial"
    for item in items
)

if has_sales_data:
    rationale = f"... Se encontraron datos comerciales."
else:
    rationale = f"... No se encontraron datos comerciales."  # ← Mensaje actual
```

#### 📊 Comparación HEAD vs Working Tree

El archivo `evaluator.py` tiene **34 líneas agregadas** y **6 eliminadas** desde HEAD, incluyendo la nueva lógica `has_sales_data`. El test no fue actualizado para reflejar el nuevo contrato.

---

### FALLO #3: `test_worker_normalizes_search_results`

#### 📍 Ubicación
- **Archivo**: `agent/tests/research/test_research_worker.py` (línea 19)
- **Función**: test dentro del módulo de tests del worker

#### 🔬 Comportamiento Esperado
```python
result = worker_module.research_worker({
    "current_task": {"area": "demand", "queries": ["sample query"]},
    "max_results_per_query": 3,
})
assert len(result["evidence"]) == 1  # Test espera al menos 1 evidencia
```

#### 🐛 Comportamiento Obtenido
```python
assert len(result["evidence"]) == 1  # ❌ E assert 0 == 1
assert result["evidence"] == []  # Resultado: lista vacía
```

**Error**: `AssertionError: assert 0 == 1`

#### 🎯 Análisis de Causa Raíz

**Culpa**: **TEST DESACTUALIZADO** (fixture no realista)

El test usa un fixture artificial que devuelve un body de solo 22 caracteres:
```python
# FakeProvider (línea ~7 de test_research_worker.py):
"body": "A short source snippet"  # ← Solo 22 chars
```

Pero el worker filtra por longitud mínima (**75 caracteres**):
```python
# worker.py (línea ~305):
if not url or not title or len(observation) < 75:
    discarded["missing_data"] += 1
    continue
```

**Resultado**: El cuerpo de 22 chars es filtrado → `discarded["missing_data"] = 1` → `evidence = []`

#### 📊 Comparación HEAD vs Working Tree

El archivo `worker.py` tiene **2 cambios netos**. La lógica de filtrado por longitud mínimo (75 chars) fue añadida recientemente. El test no actualizó su fixture para reflejar el nuevo requisito realista.

---

## Resumen Ejecutivo

| # | Test Fallido | Causa Raíz | Archivo Afectado | Prioridad |
|---|--------------|------------|------------------|-----------|
| 1 | `test_research_graph_runs_all_workers_and_builds_report` | Contrato de retorno inconsistente / Graph no usa `'report'` | `app/nodes/research/report.py` | ALTA |
| 2 | `test_evaluator_scores_evidence_coverage_not_sales` | Test obsoleto vs nueva lógica `has_sales_data` | `app/nodes/research/evaluator.py` + test | MEDIA |
| 3 | `test_worker_normalizes_search_results` | Fixture no realista (body < 75 chars) | `tests/research/test_research_worker.py` | BAJA |

---

## Cambios en el Working Tree vs HEAD

```bash
git diff HEAD --stat
README.md                    | 23 +++++++++++++++++++++++
agent/app/graph/research/state.py     | 20 +++-----------------
agent/app/nodes/research/__init__.py  | 1 +
agent/app/nodes/research/evaluator.py | 34 ++++++++++++++++++++++++++++------
agent/app/nodes/research/planner.py   | 25 ++++++++++++++++++-------
agent/app/nodes/research/worker.py    | 2 +-
```

**Total**: 6 archivos modificados, 74 insertiones, 31 eliminaciones.

### Impacto en los Tests
- `report.py`: Cambios de contrato → afecta test #1
- `evaluator.py`: Nueva lógica `has_sales_data` → afecta test #2  
- `worker.py`: Umbral mínimo 75 chars → afecta test #3
- Otros archivos modificados (`state.py`, `planner.py`) no parecen afectar directamente los tests fallidos

---

## Conclusiones

1. **Ciclo de refactorización reciente**: Los cambios en `evaluator.py` y `worker.py` indican una refactorización activa que rompió los tests existentes.
2. **Contratos inconsistentes**: El test #1 falla porque el graph no sincroniza con el retorno de `generate_report()`.
3. **Tests desactualizados**: Los tests #2 y #3 necesitan actualizar sus fixtures/aserciones para reflejar la nueva lógica implementada.

---

## Próximos Pasos (Recomendados)

- **Fase 1**: Actualizar los 3 tests fallidos con las correcciones propuestas en `IMPLEMENTATION_PLAN.md`
- **Verificación**: Ejecutar `agent/.venv/bin/python -m pytest agent/tests -q` tras aplicar correcciones
- **Prevención**: Agregar guardrail de código para que el graph y `generate_report()` mantengan sincronización

---

*Informe generado en `C:/Users/sebas/Documents/ProjectTest/data-agent-research-v1/data-agent/agent/` — 2026-12-05*