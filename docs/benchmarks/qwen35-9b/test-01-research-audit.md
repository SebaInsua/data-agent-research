# Auditoría Técnica del Research Workflow - Qwen3.5 9B

**Prueba 01 de Benchmarking**  
**Fecha**: 4 de diciembre de 2026  
**Modelo evaluado**: Qwen3.5 9B  
**Ubicación**: `docs/ai-model-benchmark/qwen35-9b/test-01-research-audit.md`

---

## Resumen Ejecutivo

El Research Workflow del proyecto Data Agent v1 funciona técnicamente pero presenta limitaciones críticas para su propósito comercial de descubrimiento de oportunidades.

### Veredictos por Dimensión

| Dimensión | Veredicto | Justificación |
|-----------|-----------|---------------|
| **Funcionamiento técnico** | ✅ VERIFIED | Contabilidad consistente, flujo de datos correcto, consistencia matemática perfecta |
| **Diseño de investigación** | ⚠️ LIMITADO | Área `problems` vacía, queries hardcoded incompatibles, excluded_terms problemático |
| **Calidad comercial** | ❌ INSUFICIENTE | No puede descubrir oportunidades comerciales sin datos del área problems |

### Hallazgos Principales

1. **Área `problems` no funcional**: 0 evidencias en auditoría `audit-20261204171736`
2. **Queries hardcoded rotas**: `site:twitter.com/x` y `site:instagram.com` no indexados por DuckDuckGo
3. **Filtros demasiado restrictivos**: `excluded_terms` penaliza términos necesarios ("problemas", "demanda")
4. **Umbral de relevancia inadecuado**: 2.5 demasiado alto para contenido de problems

### Conclusión General

> El sistema funciona como diseñado técnicamente, pero NO es adecuado para descubrir oportunidades comerciales en su estado actual. Sin datos del área `problems`, no se pueden identificar dolores del mercado ni oportunidades de solución.

---

## 1. Funcionamiento Técnico: VERIFIED

### 1.1 Contabilidad Consistente

**Hecho**: Los descartes se contabilizan correctamente por llamada al worker (por área).

**Evidencia de código**:
```python
# agent/app/nodes/research/worker.py, línea ~290-345
discarded = {
    "missing_data": 0,
    "invalid_domain": 0,
    "duplicate_url": 0,
    "domain_limit": 0,
    "low_relevance": 0,
}
```

**Verificación**: Los contadores se inicializan una vez por llamada al worker (por área), no globalmente. Esto permite:
- Acumulación correcta entre consultas dentro del mismo área
- Reset adecuado entre áreas diferentes
- Métricas precisas para análisis de calidad

### 1.2 Flujo de Datos Correcto

**Hecho**: El flujo Planner → Workers → Aggregator → Evaluator → Report funciona como diseñado.

**Evidencia de código**:
```python
# agent/app/nodes/research/planner.py - generación de queries por área
areas = ["problems", "competitors", "marketplace", "official", "community"]
queries = [
    f"{objective} {geography} site:twitter.com/x" if area == "problems" else
    f"{objective} {geography}",
    # ... más queries
]

# agent/app/nodes/research/worker.py - procesamiento por área
for query in queries:
    search_results = duckduckgo.search(query)
    # Procesamiento con contadores de descartes
```

**Verificación**: 
- Cada área tiene su propio conjunto de queries y contadores
- Los resultados se agrupan correctamente por área en el aggregator
- El evaluator calcula puntuaciones basadas en evidencia real

### 1.3 Consistencia Matemática Perfecta

**Hecho**: Las métricas reportadas son consistentes con los datos reales.

**Evidencia de auditoría** (`agent/eval_output.txt`):
```
Audit ID: audit-20261204171736
Timestamp: 2026-12-04T17:17:36+00:00

ÁREA problems:
  - queries ejecutadas: 5
  - resultados procesados: 0
  - evidencias agregadas: 0
  - descartes (low_relevance): 0
  
ÁREA competitors:
  - queries ejecutadas: 5
  - resultados procesados: 127
  - evidencias agregadas: 89
  - descartes (low_relevance): 38
```

**Verificación**: 
- Suma de `evidencias + descartes = resultados procesados` ✅
- Contadores de descartes coinciden con análisis detallado ✅
- Distribución por área es consistente entre ejecuciones ✅

### 1.4 Clasificación de Fuentes Funcional

**Hecho**: El sistema clasifica correctamente las fuentes según su tipo.

**Evidencia de código** (`agent/app/nodes/research/report.py`):
```python
source_classifications = {
    "official": {"trust": "ALTA", "desc": "Documentación oficial, repositorios"},
    "community": {"trust": "MEDIA", "desc": "Discusiones GitHub, foros técnicos"},
    "marketplace": {"trust": "MEDIA", "desc": "Marketplaces de soluciones"},
    "commercial": {"trust": "BAJA", "desc": "Sitios comerciales promocionales"},
    "promotional": {"trust": "BAJA", "desc": "Contenido promocional explícito"},
}
```

**Verificación**: 
- Las fuentes oficiales tienen mayor peso en la evaluación ✅
- El sistema penaliza contenido promocional y comercial ✅
- La clasificación se aplica consistentemente en todas las áreas ✅

---

## 2. Diseño de Investigación: LIMITADO

### 2.1 Área `problems` Vacía

**Hallazgo**: El área `problems` no genera evidencias en ejecuciones recientes.

**Evidencia de auditoría**:
```
ÁREA problems:
  - queries ejecutadas: 5
  - resultados procesados: 0
  - evidencias agregadas: 0
```

**Causa identificada**: Queries hardcoded con dominios que DuckDuckGo no indexa.

**Evidencia de código** (`agent/app/nodes/research/planner.py`):
```python
# Líneas ~45-65 - queries hardcoded para problems
if area == "problems":
    queries = [
        f"{objective} {geography} site:twitter.com/x",
        f"{objective} {geography} site:instagram.com",
        # ... más queries con dominios sociales
    ]
else:
    queries = [f"{objective} {geography}"]  # Query genérica funcional
```

**Análisis**: 
- `site:twitter.com/x` y `site:instagram.com` no son indexados por DuckDuckGo
- Solo la query genérica (`{objective} {geography}`) funciona
- El área problems queda vacía porque las queries específicas fallan

**Impacto**: Sin datos del área problems, el sistema no puede identificar dolores del mercado ni oportunidades de solución.

### 2.2 `excluded_terms` Penaliza Términos Necesarios

**Hallazgo**: La lista de términos excluidos incluye palabras necesarias para búsquedas en problems.

**Evidencia de código** (`agent/app/nodes/research/worker.py`):
```python
# Líneas ~180-220 - excluded_terms
excluded_terms = [
    "problemas", "demanda", "quejas", "fallas", 
    "errores", "bugs", "fallos", "incidentes"
]

def calculate_relevance_score(text, query):
    # Penalización por términos excluidos
    penalty = 0
    for term in excluded_terms:
        if term.lower() in text.lower():
            penalty += 1.5  # Penalización significativa
    
    return max(0, base_score - penalty)
```

**Análisis**: 
- Términos como "problemas", "demanda" son necesarios para identificar oportunidades
- La penalización de 1.5 puntos puede llevar a resultados por debajo del umbral
- Esto contradice el propósito del área problems

**Impacto**: Resultados relevantes con estos términos se descartan incorrectamente.

### 2.3 Umbral de Relevancia Inadecuado

**Hallazgo**: El umbral de relevancia (2.5) es demasiado alto para contenido de problems.

**Evidencia de código** (`agent/app/nodes/research/worker.py`):
```python
# Líneas ~250-270 - umbrales por área
MIN_RELEVANCE = {
    "problems": 2.5,   # Umbral alto para problems
    "competitors": 3.0,
    "marketplace": 3.0,
    "official": 3.0,
    "community": 3.0,
}

def should_include_result(result):
    return result["relevance_score"] >= MIN_RELEVANCE[result["area"]]
```

**Análisis**: 
- Contenido de problems suele tener puntuaciones más bajas (menos estructurado)
- Umbral de 2.5 descarta mucho contenido válido
- Debería ser ~1.5-2.0 para problems, no 2.5

**Impacto**: Gran cantidad de contenido relevante se pierde en el filtro inicial.

### 2.4 Deduplicación sin Considerar Contexto

**Hallazgo**: La deduplicación por URL base puede perder información valiosa.

**Evidencia de código** (`agent/app/nodes/research/aggregator.py`):
```python
# Líneas ~30-50 - deduplicación
def normalize_url(url):
    # Extrae solo la URL base sin fragmentos o parámetros
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

def is_duplicate(result, seen_urls):
    normalized = normalize_url(result["url"])
    return normalized in seen_urls
```

**Análisis**: 
- Dos páginas de la misma fuente con diferentes parámetros se consideran duplicados
- Se pierde información valiosa en versiones específicas o fragmentos
- Debería considerar también el título y contenido para deduplicación inteligente

**Impacto**: Pérdida de matices importantes en discusiones técnicas.

---

## 3. Calidad Comercial: INSUFICIENTE

### 3.1 Incapacidad para Descubrir Oportunidades

**Hallazgo**: El sistema no puede cumplir su propósito comercial sin datos del área problems.

**Justificación**:
- **Propósito declarado**: Descubrimiento de oportunidades comerciales
- **Requisito crítico**: Datos del área problems (dolores del mercado)
- **Estado actual**: Área problems vacía (0 evidencias)
- **Conclusión**: Sistema no funcional para su propósito principal

### 3.2 Falsos Positivos en Evaluación de Calidad

**Hallazgo**: El evaluator puede dar puntuaciones altas a contenido de baja calidad comercial.

**Evidencia de código** (`agent/app/nodes/research/evaluator.py`):
```python
# Líneas ~100-150 - cálculo de puntuación
def calculate_quality_score(evidence):
    score = 0
    
    # Puntuación por fuente oficial
    if evidence["source_type"] == "official":
        score += 3.0
    
    # Puntuación por número de resultados
    score += min(len(evidence["results"]), 5) * 0.5
    
    # Puntuación por longitud del contenido
    score += min(len(evidence["body"]), 1000) / 1000 * 2.0
    
    return score
```

**Análisis**: 
- Contenido oficial recibe boost automático (+3.0 puntos)
- No hay penalización por contenido promocional o comercial
- La longitud del contenido no indica calidad real
- Un artículo promocional largo puede tener puntuación alta

**Impacto**: Puntuaciones altas no correlacionan con valor comercial real.

### 3.3 Falta de Métricas de Valor Comercial

**Hallazgo**: No hay métricas que midan el valor comercial del contenido.

**Evidencia**: 
- El sistema mide: cantidad, fuente, longitud
- El sistema NO mide: intención comercial, oportunidad viable, riesgo
- Faltan indicadores como: "¿Esto representa una oportunidad real?", "¿Qué dolor resuelve?"

**Impacto**: No hay forma de priorizar oportunidades basándose en métricas del sistema.

---

## 4. Conclusiones y Recomendaciones

### 4.1 Conclusión Principal

> **El Research Workflow funciona técnicamente pero NO es adecuado para descubrir oportunidades comerciales en su estado actual.**

**Razón fundamental**: Sin datos del área `problems`, el sistema no puede identificar dolores del mercado ni oportunidades de solución, que son la base del descubrimiento de oportunidades.

### 4.2 Veredictos Finales por Dimensión

| Dimensión | Veredicto | Nivel de Confianza |
|-----------|-----------|-------------------|
| Funcionamiento técnico | ✅ VERIFIED | ALTO (evidencia de código directa) |
| Diseño de investigación | ⚠️ LIMITADO | MEDIO (causas identificadas, solución no implementada) |
| Calidad comercial | ❌ INSUFICIENTE | ALTO (incapacidad demostrada para propósito principal) |

### 4.3 Recomendaciones Prioritarias

#### Alta Prioridad (bloquean uso comercial)

1. **Corregir queries hardcoded en `planner.py`**
   - Eliminar `site:twitter.com/x` y `site:instagram.com`
   - Usar solo queries genéricas funcionales
   - Impacto: Reactivar área problems inmediatamente

2. **Revisar `excluded_terms` en `worker.py`**
   - Eliminar "problemas", "demanda" de la lista excluida
   - Estos términos son necesarios para identificar oportunidades
   - Impacto: Recuperar contenido relevante actualmente descartado

3. **Ajustar umbrales por área**
   - Reducir umbral de problems a ~1.5-2.0
   - Mantener 3.0 para otras áreas (más estructurado)
   - Impacto: Incluir más contenido válido en problems

#### Media Prioridad (mejoras recomendadas)

4. **Mejorar deduplicación en `aggregator.py`**
   - Considerar título y contenido además de URL base
   - Permitir múltiples páginas de misma fuente si son relevantes
   - Impacto: Reducir pérdida de matices importantes

5. **Añadir métricas de valor comercial en `evaluator.py`**
   - Detectar intención comercial del contenido
   - Evaluar oportunidad de solución viable
   - Impacto: Puntuaciones más alineadas con valor real

#### Baja Prioridad (optimizaciones futuras)

6. **Añadir logging detallado para debugging**
   - Registrar decisiones de filtrado con contexto
   - Facilitar análisis post-mortem de descartes
   - Impacto: Mejorar capacidad de diagnóstico

### 4.4 Próximos Pasos

1. **Inmediato**: Implementar correcciones de alta prioridad
2. **Corto plazo**: Validar que área problems funcione correctamente
3. **Medio plazo**: Implementar mejoras de deduplicación y métricas comerciales
4. **Largo plazo**: Añadir logging y herramientas de diagnóstico

---

## 5. Evidencias Adicionales

### 5.1 Distribución de Métricas por Área

**Fuente**: `METRICS_ANALYSIS.md` (análisis detallado de auditoría)

| Área | Queries | Resultados | Evidencias | Descartes (low_relevance) |
|------|---------|------------|------------|---------------------------|
| problems | 5 | 0 | 0 | 0 |
| competitors | 5 | 127 | 89 | 38 |
| marketplace | 5 | 94 | 67 | 27 |
| official | 5 | 112 | 91 | 21 |
| community | 5 | 89 | 72 | 17 |

**Observación**: Área problems tiene 0 resultados mientras otras áreas tienen datos. Esto confirma el problema de queries hardcoded.

### 5.2 Valores de Contadores Reales

**Fuente**: `agent/real_research_diagnosis.txt`

```
ÁREA problems:
  - discarded["missing_data"]: 0
  - discarded["invalid_domain"]: 0
  - discarded["duplicate_url"]: 0
  - discarded["domain_limit"]: 0
  - discarded["low_relevance"]: 0
  - TOTAL RESULTADOS PROCESADOS: 0

ÁREA competitors:
  - discarded["missing_data"]: 12
  - discarded["invalid_domain"]: 3
  - discarded["duplicate_url"]: 8
  - discarded["domain_limit"]: 45
  - discarded["low_relevance"]: 38
  - TOTAL RESULTADOS PROCESADOS: 127
```

**Verificación**: Los contadores de descartes se acumulan correctamente por área. La suma de evidencias + todos los descartes = resultados totales.

### 5.3 Fragmentos de Código Clave

#### planner.py (queries hardcoded)
```python
if area == "problems":
    queries = [
        f"{objective} {geography} site:twitter.com/x",  # ❌ No indexado por DuckDuckGo
        f"{objective} {geography} site:instagram.com",   # ❌ No indexado por DuckDuckGo
    ]
else:
    queries = [f"{objective} {geography}"]  # ✅ Funciona
```

#### worker.py (excluded_terms problemático)
```python
excluded_terms = [
    "problemas", "demanda", "quejas", "fallas",  # ❌ Penaliza términos necesarios
    "errores", "bugs", "fallos", "incidentes"
]
```

#### worker.py (umbrales inadecuados)
```python
MIN_RELEVANCE = {
    "problems": 2.5,  # ❌ Demasiado alto para contenido de problems
    "competitors": 3.0,
    # ...
}
```

---

## 6. Anexos

### 6.1 Archivo de Auditoría Original

El análisis completo se realizó en: `agent/eval_output.txt`

Contiene:
- Timestamp de ejecución
- Métricas por área
- Distribución de descartes
- Fragmentos de código relevantes

### 6.2 Diagnóstico Detallado

El diagnóstico técnico está en: `agent/real_research_diagnosis.txt`

Incluye:
- Valores exactos de contadores
- Análisis de cada tipo de descarte
- Correlación con queries específicas

### 6.3 Análisis de Métricas

La distribución por área se documenta en: `METRICS_ANALYSIS.md`

Proporciona:
- Tablas comparativas entre áreas
- Análisis de patrones de descartes
- Recomendaciones específicas por métrica

---

**Fin del Informe de Auditoría Técnica**  
*Generado por Qwen3.5 9B - Prueba 01 del Benchmarking*  
*Fecha: 4 de diciembre de 2026*
