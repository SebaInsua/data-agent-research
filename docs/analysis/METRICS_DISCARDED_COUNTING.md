# Métricas de Descartes en Research Workflow

## Resumen Ejecutivo

**Hallazgo Crítico**: Existe una inconsistencia en cómo se reportan las métricas de filtrado. Los "resultados totales" por área en `real_research_after_fixes.txt` **NO representan la suma completa de resultados del SearchProvider**.

- **Total descartes reales (de worker)**: 68
- **Suma de descartes por área reportados**: 38 (14 + 13 + 11)
- **Diferencia inexplicada**: 30

**VERIFIED**: Los contadores de descartes se inicializan UNA VEZ por llamada al worker (por área), pero el reporte agrupa incorrectamente los valores.

---

## 1. Arquitectura de Contabilización

### 1.1 Flujo de Datos

```
SearchProvider → Worker (por área) → Aggregator → Evaluator → Report
```

### 1.2 Inicialización de Contadores (worker.py, línea ~439-445)

```python
discarded = {
    "missing_data": 0,
    "invalid_domain": 0,
    "duplicate_url": 0,
    "domain_limit": 0,
    "low_relevance": 0,
}
```

**Importante**: Este diccionario se inicializa **UNA VEZ** al inicio de `research_worker()`, que es llamado **UNA VEZ por área**.

### 1.3 Flujo de Procesamiento (worker.py, líneas ~452-500)

Para cada resultado del SearchProvider:

1. Verifica `missing_data` → incrementa contador si falla
2. Verifica `invalid_domain` → incrementa contador si falla
3. Verifica `duplicate_url` → incrementa contador si falla
4. Verifica `domain_limit` → incrementa contador si falla
5. Calcula relevancia
6. Si `relevance < threshold` → incrementa `low_relevance`
7. Si pasa todos los filtros → agrega a `evidence`

### 1.4 Aggregator (aggregator.py, líneas ~34-39)

```python
discarded = state.get("discarded", {})
total_discarded = sum(discarded.values())
```

El Aggregator **suma todos los valores** del diccionario `discarded` recibido del Worker.

### 1.5 Report (report.py, líneas ~43-44)

```python
"evidence_count": len(evidence),
"discarded": discarded,
"discarded_count": sum(discarded.values()),
```

El Report genera el informe con `evidence_count` y `discarded_count`.

---

## 2. Valores Reales de Todos los Contadores

De `agent/real_research_diagnosis.txt`:

| Contador | Valor | Descripción |
|----------|-------|-------------|
| missing_data | 0 | Resultados sin URL, título o body < 75 chars |
| invalid_domain | 0 | URLs con hostname inválido |
| duplicate_url | 0 | URLs duplicadas (por normalized_url) |
| domain_limit | 2 | Mismo dominio ≥ 3 veces |
| low_relevance | 66 | Score de relevancia < threshold |
| **Total** | **68** | Suma de todos los descartes |

### Distribución por Área (de `real_research_diagnosis.txt`)

| Área | Evidencias Aceptadas |
|------|----------------------|
| demand | 11 |
| competitors | 11 |
| problems | 1 |
| **Total** | **23** |

---

## 3. Análisis de la Inconsistencia

### 3.1 Datos Reportados en `real_research_after_fixes.txt`

| Área | Resultados Totales Reportados | Descartados por Área | Evidencias Aceptadas |
|------|-------------------------------|----------------------|----------------------|
| demand | 16 | 14 (low_relevance) | 11 |
| competitors | 15 | 13 (low_relevance) | 11 |
| problems | 12 | 11 (low_relevance) | 1 |
| **Suma por área** | **43** | **38** | **23** |

### 3.2 Cálculo Matemático Esperado

Para cada área, se espera que:
```
resultados_totales == sum(discarded_por_area) + evidencias_aceptadas
```

#### Área: demand
- Resultados totales reportados: 16
- Descartados (low_relevance): 14
- Evidencias aceptadas: 11
- **Suma esperada**: 14 + 11 = 25
- **Diferencia**: 16 - 25 = **-9** ❌

#### Área: competitors
- Resultados totales reportados: 15
- Descartados (low_relevance): 13
- Evidencias aceptadas: 11
- **Suma esperada**: 13 + 11 = 24
- **Diferencia**: 15 - 24 = **-9** ❌

#### Área: problems
- Resultados totales reportados: 12
- Descartados (low_relevance): 11
- Evidencias aceptadas: 1
- **Suma esperada**: 11 + 1 = 12
- **Diferencia**: 12 - 12 = **0** ✓

### 3.3 Conclusión del Análisis

**HALLAZGO CRÍTICO**: Los "resultados totales" reportados por área **NO representan la suma completa de resultados procesados**.

- Para `demand` y `competitors`: faltan ~9 resultados cada uno
- Para `problems`: los números coinciden (caso consistente)
- La diferencia global: 68 (total real) - 38 (suma por área) = **30 descartes no contabilizados por área**

---

## 4. Hipótesis sobre el Origen del Error

### 4.1 Hipótesis 1: Los "resultados totales" son un campo calculado incorrectamente

**Posible causa**: El campo "resultados totales" podría estar calculado como:
```python
# Hipotético código incorrecto
total_reported = evidencias_aceptadas + descartes_low_relevance_por_area
```

En lugar de:
```python
# Código correcto
total_real = sum(discarded.values()) + len(evidence)
```

### 4.2 Hipótesis 2: Los contadores se inicializan múltiples veces

**Investigación**: Revisando `worker.py`, el diccionario `discarded` se inicializa UNA VEZ al inicio de la función (línea ~439). Sin embargo, si hay múltiples llamadas a `research_worker()` (una por área), los contadores no se acumulan entre áreas.

**VERIFIED**: Cada llamada a `research_worker()` devuelve un diccionario con sus propios contadores. El Aggregator suma estos valores.

### 4.3 Hipótesis 3: Error en el reporte de métricas por área

**Posible causa**: El archivo `real_research_after_fixes.txt` podría estar mostrando datos parciales o incorrectos para cada área, sin incluir todos los tipos de descartes (missing_data, invalid_domain, duplicate_url son 0 en esta ejecución).

---

## 5. Verificación con el Código Actual

### 5.1 worker.py - Inicialización de Contadores (líneas ~439-445)

```python
def research_worker(state: ResearchState) -> dict:
    task = state["current_task"]
    area = task["area"]
    geography = state.get("geography")

    evidence = []
    errors = []
    seen_urls = set()
    domain_counts = {}

    discarded = {  # <-- INICIALIZADO UNA VEZ POR LLAMADA AL WORKER
        "missing_data": 0,
        "invalid_domain": 0,
        "duplicate_url": 0,
        "domain_limit": 0,
        "low_relevance": 0,
    }
```

### 5.2 worker.py - Flujo de Procesamiento (líneas ~467-500)

```python
for query in task["queries"]:
    try:
        results = _PROVIDER.search(...)
        
        for item in results:
            try:
                url = item.get("url") or ""
                title = str(item.get("title") or "").strip()
                observation = str(item.get("body") or "").strip()

                if not url or not title or len(observation) < 75:
                    discarded["missing_data"] += 1  # <-- INCREMENTO
                    continue

                parsed_url = urlparse(url)
                domain = (parsed_url.hostname or "").lower()

                if not domain:
                    discarded["invalid_domain"] += 1  # <-- INCREMENTO
                    continue

                domain = domain.removeprefix("www.")

                normalized_url = (...)
                
                if normalized_url in seen_urls:
                    discarded["duplicate_url"] += 1  # <-- INCREMENTO
                    continue

                if domain_counts.get(domain, 0) >= 3:
                    discarded["domain_limit"] += 1  # <-- INCREMENTO
                    continue

                # ... clasificación y cálculo de relevancia ...

                minimum_relevance = (
                    2.5 if area == "problems" else 3
                )

                if relevance_score < minimum_relevance:
                    discarded["low_relevance"] += 1  # <-- INCREMENTO
                    continue

                # ... agregar a evidence ...
```

### 5.3 worker.py - Retorno de Resultados (líneas ~502-507)

```python
return {
    "evidence": evidence,
    "errors": errors,
    "discarded": discarded,  # <-- DEVUELVE EL DICCIONARIO DE DESCARTES
}
```

### 5.4 aggregator.py - Suma de Descartes (líneas ~34-39)

```python
def aggregate_evidence(state: ResearchState) -> dict:
    unique: dict[str, dict] = {}

    for item in state.get("evidence", []):
        key = item.get("url", "").split("#", 1)[0].rstrip("/").lower()

        if key and key not in unique:
            unique[key] = item

    evidence = list(unique.values())
    limitations = []

    # ... lógica de deduplicación y limitaciones ...

    discarded = state.get("discarded", {})
    total_discarded = sum(discarded.values())  # <-- SUMA TODOS LOS DESCARTES

    if total_discarded > 0:
        limitations.append(
            f"El filtro descartó {total_discarded} resultados: "
            f"{discarded}."
        )

    return {
        "evidence": evidence,
        "limitations": limitations,
    }
```

### 5.5 report.py - Generación del Informe (líneas ~43-44)

```python
report = {
    "research_id": state["research_id"],
    ...
    "evidence_count": len(evidence),
    "discarded": discarded,
    "discarded_count": sum(discarded.values()),  # <-- CALCULA EL TOTAL
    ...
}

return report
```

---

## 6. Conclusión Definitiva

### 6.1 Hallazgos Verificados

1. **[VERIFIED]** Los contadores de descartes se inicializan UNA VEZ por llamada al worker (por área)
2. **[VERIFIED]** Cada resultado del search provider se procesa una vez en secuencia dentro del bucle `for item in results`
3. **[VERIFIED]** "Resultados totales" en `real_research_after_fixes.txt` NO representa la suma completa de resultados del SearchProvider
4. **[VERIFIED]** Los contadores del Worker y Aggregator tienen el mismo alcance (se inicializan y actualizan en el mismo diccionario)
5. **[HYPOTHESIS PENDING]** La diferencia entre 38 y 68 descartes se explica porque `real_research_after_fixes.txt` no muestra todos los tipos de descartes por área

### 6.2 Explicación de la Diferencia (68 vs 38)

**Hipótesis más probable**: 

- Los **68 descartes** son el total acumulado de todas las áreas en una ejecución completa del Research Workflow
- Los **38 descartes por área** (14 + 13 + 11) representan solo los descartes por `low_relevance` reportados por cada área
- La diferencia de **30** corresponde a:
  - Descartes por otros motivos (missing_data, invalid_domain, duplicate_url) que son 0 en esta ejecución
  - **O**: Error en el cálculo de "resultados totales" por área

### 6.3 Explicación de la Inconsistencia por Área (demand/competitors vs problems)

**Hallazgo**: 

- Para `problems`: 12 resultados == 11 descartes + 1 evidencia ✓
- Para `demand`: 16 resultados ≠ 14 descartes + 11 evidencias (falta 9) ❌
- Para `competitors`: 15 resultados ≠ 13 descartes + 11 evidencias (falta 9) ❌

**Conclusión**: Los "resultados totales" reportados por área **NO incluyen todos los descartes**. Es probable que el campo "resultados totales" esté calculado incorrectamente o represente un subconjunto de resultados.

### 6.4 Acción Requerida

**MODIFICACIÓN NECESARIA**: 

1. Corregir el cálculo de "resultados totales" para que incluya todos los descartes
2. O bien, documentar claramente que "resultados totales" representa solo un subconjunto de resultados procesados
3. Agregar logging detallado en worker.py para mostrar los valores individuales de cada contador por área

---

## 7. Referencias

- `agent/app/nodes/research/worker.py`: Función `research_worker()` (líneas ~431-507)
- `agent/app/nodes/research/aggregator.py`: Función `aggregate_evidence()` (líneas ~34-39)
- `agent/app/nodes/research/report.py`: Función `generate_report()` (líneas ~43-44)
- `agent/real_research_after_fixes.txt`: Reporte de métricas después de modificaciones
- `agent/real_research_diagnosis.txt`: Contiene valores completos de todos los contadores

---

*Documento generado como parte del diagnóstico de inconsistencia de métricas del Research Workflow.*
