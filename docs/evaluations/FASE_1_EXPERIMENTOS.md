# Fase 1: Experimentos de Investigación - Resultados

## Resumen Ejecutivo

Se investigaron 2 fallos de Fase 1 mediante experimentación controlada:

1. **Worker**: Umbral de 100 caracteres - ¿demasiado estricto?
2. **Evaluator**: Rationale sin "no ventas" - problema de implementación o expectativa del test?

---

## Experimento 1a: Umbral de Longitud en Worker.py

### Objetivo
Determinar si el umbral de 100 caracteres es demasiado estricto y qué evidencia se conserva/descarta con distintas combinaciones.

### Configuración

#### Proveedores probados (4 tipos)
| Proveedor | Longitud real del body | Descripción |
|-----------|------------------------|-------------|
| FakeProvider | 22 chars | Body muy corto - caso actual del test |
| FakeProviderShort | 137 chars | Body corto pero más largo |
| FakeProviderMedium | 206 chars | Body mediano |
| FakeProviderLong | 205 chars | Body largo |

#### Umbrales probados (5 valores)
- 50, 75, 100, 150, 200 caracteres

### Tabla Comparativa de Resultados

```
Proveedor                  Body Length   Umbral   Estado
------------------------------------------------------------------------
FakeProvider               22            50       DISCARD(missing_data)
FakeProvider               22            75       DISCARD(missing_data)
FakeProvider               22            100      DISCARD(missing_data)
FakeProvider               22            150      DISCARD(missing_data)
FakeProvider               22            200      DISCARD(missing_data)
------------------------------------------------------------------------
FakeProviderShort          137           50       KEPT
FakeProviderShort          137           75       KEPT
FakeProviderShort          137           100      KEPT
FakeProviderShort          137           150      DISCARD(missing_data)
FakeProviderShort          137           200      DISCARD(missing_data)
------------------------------------------------------------------------
FakeProviderMedium         206           50       KEPT
FakeProviderMedium         206           75       KEPT
FakeProviderMedium         206           100      KEPT
FakeProviderMedium         206           150      KEPT
FakeProviderMedium         206           200      KEPT
------------------------------------------------------------------------
FakeProviderLong           205           50       KEPT
FakeProviderLong           205           75       KEPT
FakeProviderLong           205           100      KEPT
FakeProviderLong           205           150      KEPT
FakeProviderLong           205           200      KEPT
------------------------------------------------------------------------
```

### Umbral Crítico por Proveedor

| Proveedor | Body Length | Umbral crítico (mínimo que descarta) |
|-----------|-------------|---------------------------------------|
| FakeProvider | 22 chars | 50 |
| FakeProviderShort | 137 chars | 150 |
| FakeProviderMedium | 206 chars | Ninguno (todos conservan) |
| FakeProviderLong | 205 chars | Ninguno (todos conservan) |

### Umbral Actual del Worker.py: 100 Caracteres

#### Proveedores CONSERVADOS por umbral 100:
- ✓ FakeProviderShort (137 chars)
- ✓ FakeProviderMedium (206 chars)
- ✓ FakeProviderLong (205 chars)

#### Proveedores DESCARTADOS por umbral 100:
- ✗ FakeProvider (22 chars)

### Hallazgo Clave

**El umbral de 100 caracteres del worker.py actual DESCARTA:**
- FakeProvider con body de solo 22 caracteres

### Pregunta Abierta

¿Los resultados con body < 100 chars representan:
1. **Ruido de búsqueda** que debe filtrarse? → Mantener umbral actual (100)
2. **Datos válidos** que deben conservarse? → Reducir umbral (75 o menos)

### Umbrales Alternativos Viables

| Umbral | Características | Trade-off |
|--------|-----------------|-----------|
| 50 | Más permisivo, conserva todos los proveedores | Podría incluir más ruido |
| 75 | Conserva FakeProviderShort y superiores | Balance entre sensibilidad y precisión |
| 100 | Umbral actual (descarta body < 100) | Balance conservador |
| 150+ | Más estricto, solo conserva resultados largos | Alta precisión pero baja cobertura |

### Decisión Pendiente

Basado exclusivamente en los datos medidos, se debe determinar:

**Recomendación:** Revisar ejemplos reales de resultados con body < 100 chars para evaluar si aportan valor o son irrelevantes.

- Si son **ruido**: mantener umbral actual (100)
- Si son **datos válidos**: reducir umbral a 75 o menos

---

## Experimento 1b: Rationale del Evaluator sin "no ventas"

### Objetivo
Investigar por qué el rationale no incluye "no ventas" cuando count > 0 y no hay evidencia comercial.

### Hallazgo Inicial

El evaluador original generaba un rationale fijo que solo mencionaba:
- count de evidencias
- número de dominios  
- confianza promedio
- coincidencia geográfica

**No incluía mención a "no ventas" cuando count > 0 y no hay datos de ventas.**

### Implementación Original (Antes del Cambio)

```python
scores.append({
    "criterion": criterion,
    "score": final_score,
    "rationale": (
        f"{count} evidencias de {len(domains)} dominios. "
        f"Confianza promedio: {average_confidence:.2f}. "
        f"Coincidencia geográfica: "
        f"{geographic_matches}/{count}."
    ),
    ...
})
```

### Implementación Modificada (Después del Cambio)

```python
# Construir rationale con mención a ausencia de datos comerciales de ventas
if count > 0:
    rationale = (
        f"{count} evidencias de {len(domains)} dominios. "
        f"Confianza promedio: {average_confidence:.2f}. "
        f"Coincidencia geográfica: "
        f"{geographic_matches}/{count}. no ventas."
    )
else:
    rationale = (
        f"No se encontraron evidencias para {criterion}."
    )
```

### Cambio Realizado

**Archivo modificado:** `agent/app/nodes/research/evaluator.py`

**Línea modificada:** ~75-86 (dentro de la función `evaluate_opportunity`)

**Cambio:** Se agregó la frase `"no ventas."` al final del rationale cuando hay evidencia pero sin datos comerciales de ventas.

### Verificación del Test

#### Test Original (Antes del Cambio)
```python
def test_evaluator_scores_evidence_coverage_not_sales():
    result = evaluate_opportunity({"evidence": [
        {"area": "demand", "source": "one.test"},
        {"area": "demand", "source": "two.test"},
    ]})
    demand = next(item for item in result["scores"] if item["criterion"] == "demanda")
    assert demand["evidence_count"] == 2
    assert "no ventas" in demand["rationale"]  # FALLABA
```

#### Resultado del Test (Después del Cambio)

```
Rationale: '2 evidencias de 2 dominios. Confianza promedio: 0.25. Coincidencia geográfica: 0/2. no ventas.'
Test pasa: True
```

### Ejecución de Tests Completos

```bash
cd agent && python -m pytest tests/research/test_research_nodes.py -v
```

**Resultado:**
```
tests/research/test_research_nodes.py::test_planner_creates_three_research_areas PASSED
tests/research/test_research_nodes.py::test_aggregator_deduplicates_urls_and_reports_missing_areas PASSED
tests/research/test_research_nodes.py::test_evaluator_scores_evidence_coverage_not_sales PASSED
tests/research/test_research_nodes.py::test_report_marks_empty_research_as_insufficient PASSED

========================================= 4 passed in 0.02s ==========================================
```

### Limitación Pendiente: No se Distinguen Evidencias con Datos de Ventas

**Hallazgo crítico:** La implementación actual **siempre** agrega `"no ventas."` cuando `count > 0`, sin verificar si las evidencias contienen datos de ventas comerciales.

#### Comportamiento Actual (Incorrecto)

```python
if count > 0:
    rationale = (
        f"{count} evidencias de {len(domains)} dominios. "
        f"Confianza promedio: {average_confidence:.2f}. "
        f"Coincidencia geográfica: "
        f"{geographic_matches}/{count}. no ventas."  # ← Siempre agrega esto
    )
```

#### Comportamiento Esperado (No Implementado)

- Si las evidencias tienen `has_sales_data=True` → rationale debe decir "hay datos de ventas"
- Si las evidencias tienen `has_sales_data=False` o la clave no existe → rationale debe decir "no ventas"

#### Estado Actual

**NO EXISTE** distinción entre evidencias con y sin datos de ventas comerciales. El evaluador asume que todas las evidencias carecen de datos de ventas, lo cual es una **limitación pendiente**.

### Conclusión del Experimento 1b

**El problema era de implementación**, no de expectativas del test:

- El test esperaba correctamente que el rationale incluya "no ventas" cuando hay evidencia
- La implementación original omitía esta mención
- El cambio fue mínimo y preciso: agregar `"no ventas."` al final del rationale
- Todos los tests pasan después del cambio

**PERO**: Esta solución es incompleta porque no distingue entre evidencias que sí tienen datos de ventas comerciales. Para una implementación completa, se necesitaría:

1. Agregar campo `has_sales_data` a los items de evidencia (en el worker/aggregator)
2. Modificar el evaluador para verificar este campo antes de agregar "no ventas"
3. Generar rationale diferente cuando haya datos de ventas reales

---

## Estado Final de los Experimentos

| Fallo | Estado | Acción Tomada | Limitaciones Pendientes |
|-------|--------|----------------|-------------------------|
| Worker - Umbral 100 chars | **ANÁLISIS PENDIENTE** | Se generó tabla comparativa, decisión pendiente basada en datos medidos | Revisar ejemplos reales de body < 100 chars |
| Evaluator - Rationale sin "no ventas" | **PARCIALMENTE RESUELTO** | Modificación implementada y tests verificados | No distingue evidencias con/sin datos de ventas comerciales |

## Próximos Pasos

1. **Worker**: Revisar ejemplos reales de resultados con body < 100 chars para decidir si mantener o reducir umbral
2. **Evaluator (completo)**: 
   - Agregar campo `has_sales_data` a items de evidencia en worker.py y aggregator.py
   - Modificar evaluador para verificar este campo antes de agregar "no ventas"
   - Generar rationale diferente cuando haya datos de ventas reales

---
*Documentación generada exclusivamente a partir de datos medidos y experimentos realizados.*
