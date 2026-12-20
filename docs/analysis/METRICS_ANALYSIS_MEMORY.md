# Análisis de Calidad de Investigación - Data Agent v1

**Research ID**: `audit-20261204171736`  
**Fecha**: 4 de diciembre de 2026  
**Market**: Productos digitales para emprendedores en Argentina

---

## RESUMEN EJECUTIVO

La investigación recibió **60 resultados** de búsqueda y procesó **17 evidencias** antes de deduplicación, resultando en **16 evidencias finales**. De los 43 resultados descartados por el worker:
- **37** por `low_relevance` (umbral de relevancia)
- **6** por `duplicate_url` (duplicados dentro del mismo área)

**Hallazgo**: El área `problems` no produjo ninguna evidencia aceptada en esta ejecución concreta. Este resultado debe analizarse sin generalizar a todas las investigaciones.

---

## 1. ANÁLISIS DE LAS 16 EVIDENCIAS ACEPTADAS (VERIFIED)

### Distribución por Área
| Área | Antes Dedup | Después Dedup | Eliminado |
|------|-------------|---------------|-----------|
| demand | 8 | 8 | 0 |
| competitors | 9 | 8 | 1 |
| problems | 0 | 0 | N/A |

### Distribución por Tipo de Evidencia
| Tipo | Cantidad |
|------|----------|
| commercial | 7 |
| generic | 2 |
| statistical | 5 |
| informational | 3 |

### Observaciones Clave (VERIFIED)

1. **Área demand está bien cubierta**: 8 evidencias de 8 antes deduplicación = 100% retención
   - Esto sugiere que las consultas para `demand` tienen buen balance entre volumen y relevancia
   
2. **Área competitors tiene pérdida por deduplicación**: 9 → 8 (1 URL duplicada)
   - La deduplicación funciona correctamente, eliminando solo 1 caso

3. **Área problems en esta ejecución concreta**: 0 evidencias aceptadas
   - Este resultado corresponde a la investigación específica `audit-20261204171736`
   - No se generaliza a todas las investigaciones; podría variar según queries, fuentes y resultados recibidos

---

## 2. ANÁLISIS DE LOS 43 RESULTADOS DESCARTADOS (HYPOTHESIS)

### Descomposición de Descartes
```json
{
  "missing_data": 0,
  "invalid_domain": 0,
  "duplicate_url": 6,
  "domain_limit": 0,
  "low_relevance": 37
}
```

### Análisis por Categoría (HYPOTHESIS)

#### A. `duplicate_url`: 6 casos (14% de descartes)
- **Descripción**: URLs normalizadas repetidas dentro del mismo área
- **Veredicto**: **NO FALSO DESCARTE** - comportamiento esperado del deduplicador
- **Justificación**: El sistema evita contar la misma fuente múltiples veces dentro del mismo área. Esto es correcto según el diseño del Aggregator.

#### B. `low_relevance`: 37 casos (86% de descartes)
- **Descripción**: Resultados con score de relevancia < umbral mínimo
- **Umbral aplicado**: 3.0 para demand/competitors, 2.5 para problems
- **Veredicto**: **HYPOTHESIS** - requiere análisis más detallado

### Hipótesis sobre `low_relevance` (HYPOTHESIS)

**Hipótesis 1**: El umbral de relevancia es demasiado alto para el área `problems`
- **Evidencia**: No tenemos datos de scores individuales para confirmar
- **Razón**: Las consultas para problemas pueden producir resultados más genéricos con menor score inicial
- **Nota**: Los 37 descartes por sí solos no demuestran que el umbral sea demasiado alto. La causa también podría estar en las consultas del Planner, las fuentes o la naturaleza de los resultados.
- **Acción recomendada**: Evaluar mediante experimentos antes de modificar umbrales

**Hipótesis 2**: El Planner no está generando consultas efectivas para `problems`
- **Evidencia faltante**: Necesitamos ver las queries generadas por el Planner para esta investigación
- **Razón**: Si las consultas son demasiado genéricas (ej: "problemas emprendedores"), los resultados tendrán baja relevancia
- **Acción recomendada**: Revisar queries del planner para problems y evaluar su efectividad

**Hipótesis 3**: Los resultados de búsqueda para problemas tienen menor calidad intrínseca
- **Evidencia faltante**: No tenemos acceso a los scores de relevancia individuales de los descartados
- **Razón**: Las búsquedas sobre "problemas" pueden retornar más contenido genérico o negativo
- **Acción recomendada**: Evaluar con experimentos controlados

---

## 3. ANÁLISIS DEL ÁREA `PROBLEMS` (HYPOTHESIS)

### Hallazgo Principal (VERIFIED)

**El área `problems` no produjo ninguna evidencia aceptada en esta investigación específica.**

### Posibles Causas (HYPOTHESIS)

#### Causa A: Consultas del Planner insuficientes o mal formuladas
- **Hipótesis**: El Planner no está generando suficientes queries específicas para problems
- **Evidencia faltante**: Necesitamos ver las queries generadas por el Planner para esta investigación
- **Acción**: Revisar `planner.py` y las consultas que genera para el área problems

#### Causa B: Umbral de relevancia demasiado alto
- **Hipótesis**: El umbral de 2.5 para problems es demasiado restrictivo
- **Evidencia faltante**: Los scores de relevancia individuales de los resultados de problems
- **Acción**: Evaluar mediante experimentos si reducir el umbral mejora resultados

#### Causa C: Filtros del Worker demasiado estrictos
- **Hipótesis**: El worker está aplicando filtros adicionales que descartan resultados válidos
- **Evidencia faltante**: Verificar logs del worker para problemas
- **Acción**: Revisar `worker.py` y los criterios de filtrado

#### Causa D: Search Provider devuelve pocos resultados relevantes
- **Hipótesis**: Tavily o DuckDuckGo no están retornando buenos resultados para queries sobre "problemas"
- **Evidencia faltante**: Los resultados crudos antes del filtrado del worker
- **Acción**: Probar con queries alternativas o aumentar `max_results_per_query`

---

## 4. EVALUACIÓN DE CALIDAD DE LA INVESTIGACIÓN (VERIFIED)

### ¿La investigación aporta información útil?

**Respuesta: PARCIALMENTE SÍ, PERO CON LIMITACIONES SIGNIFICATIVAS**

#### Lo que SÍ se descubrió (VERIFIED):
1. **Demanda**: 8 evidencias sólidas sobre productos digitales para emprendedores
   - Tipos: commercial (4), statistical (3), informational (1)
   - Cobertura geográfica mixta (Argentina, target_market, unknown)

2. **Competencia**: 8 evidencias de plataformas y marketplaces
   - Identificadas fuentes como Gumroad, Hotmart, etc.
   - Información sobre comisiones y modelos de negocio

3. **Fuentes diversas**: Se encontraron resultados de múltiples dominios
   - Reddit, Quora, CACE.org.ar, emprendedores.com.ar, etc.

#### Lo que NO se descubrió (VERIFIED):
1. **Problemas**: 0 evidencias sobre dificultades de emprendedores en esta ejecución
   - Esta es una información crítica para entender el mercado
   - Sin datos de problemas, no se pueden identificar oportunidades de solución

### Conclusión de Calidad (HYPOTHESIS)

**La investigación tiene calidad MEDIA debido a:**
1. Cobertura incompleta en esta ejecución (falta área problems)
2. Posible filtrado excesivo en problems (37 descartes por low_relevance)
3. Necesidad de evaluar queries y umbrales mediante experimentos

**Para mejorar a calidad ALTA, se requiere:**
1. Asegurar que problems produzca evidencias en futuras investigaciones
2. Evaluar umbral de relevancia y queries mediante experimentos controlados
3. Verificar fuentes y consultas del Planner para problemas

---

## 5. RECOMENDACIONES PARA EVALUAR (HYPOTHESIS)

### Experimento 1: Ajuste de Umbral para Problems
- **Objetivo**: Verificar si reducir umbral aumenta evidencias en problems
- **Cambios a probar**:
  - Reducir `min_relevance` para problems de 2.5 a 1.5
  - O ajustar dinámicamente por tipo de área
- **Métrica de éxito**: Obtener ≥5 evidencias en problems

### Experimento 2: Queries Alternativas para Problems
- **Objetivo**: Mejorar calidad de resultados con queries más específicas
- **Cambios a probar**:
  - Añadir queries con pain points específicos:
    - "dificultad cobrar clientes emprendedor"
    - "problema gestionar envíos microemprendimiento"
    - "cómo vender en Instagram sin ventas"
- **Métrica de éxito**: Aumentar relevancia promedio y evidencias aceptadas

### Experimento 3: Aumentar Resultados por Query
- **Objetivo**: Obtener más datos para filtrar después
- **Cambios a probar**:
  - Aumentar `max_results_per_query` de 3 a 5 o 6
  - Especialmente para queries de problems
- **Métrica de éxito**: Mantener calidad mientras aumenta volumen

### Experimento 4: Análisis de Scores de Relevancia
- **Objetivo**: Entender distribución de scores en problemas
- **Cambios a probar**:
  - Loggear scores de relevancia antes del filtrado
  - Identificar cutoff natural donde hay caída brusca
- **Métrica de éxito**: Encontrar umbral óptimo por área

### Experimento 5: Validación con Datos Reales
- **Objetivo**: Confirmar que los descartes son falsos o reales
- **Cambios a probar**:
  - Ejecutar investigación con logging detallado
  - Revisar manualmente algunos resultados descartados por low_relevance
- **Métrica de éxito**: Calcular tasa de falso positivo en descartes

---

## 6. INFORMACIÓN FALTANTE (UNKNOWN)

Para responder completamente a las preguntas del diagnóstico, falta:

1. **Scores de relevancia individuales** de los 43 resultados descartados
   - ¿Están cerca del umbral o muy por debajo?
   - Necesario para ajustar umbral correctamente

2. **Queries ejecutadas para problems** en esta investigación
   - ¿El Planner generó queries adecuadas?
   - ¿Las queries fueron específicas o genéricas?

3. **Resultados crudos antes del worker** para el área problems
   - ¿Cuántos resultados recibió cada query?
   - ¿Hubo suficientes para filtrar?

4. **Logs del worker** mostrando decisiones de filtrado por resultado
   - ¿Por qué exactamente se descartó cada resultado?
   - ¿Hay patrones en los descartes de problems?

5. **Comparativa entre áreas** en términos de:
   - Resultados totales recibidos por query
   - Porcentaje de evidencias aceptadas
   - Distribución de scores de relevancia

---

## 7. DIAGNÓSTICO FINAL

### Principales Problemas Identificados (VERIFIED)

1. **Área problems está vacía en esta ejecución**: No se obtuvieron evidencias para esta área crítica
2. **Posible filtrado excesivo**: 37 descartes por low_relevance sugiere umbral alto, queries pobres o ambos
3. **Falta de datos de problemas**: Sin información de problemas, no se pueden identificar oportunidades de solución

### Causas Probables (HYPOTHESIS)

1. **Umbral de relevancia demasiado alto** para el tipo de contenido que devuelve problems
2. **Queries del Planner insuficientes o mal formuladas** para problems
3. **Search Provider** puede devolver menos resultados relevantes para queries sobre "problemas"

### Recomendaciones para Evaluar (HYPOTHESIS)

1. **Reducir umbral de relevancia para problems** a 1.5-2.0 temporalmente - **PROBAR MEDIANTE EXPERIMENTO**
2. **Añadir queries específicas de pain points** al planner para problems - **PROBAR MEDIANTE EXPERIMENTO**
3. **Aumentar max_results_per_query** para problemas si es posible - **PROBAR MEDIANTE EXPERIMENTO**
4. **Ejecutar Experimento 1 (umbral)** antes de cualquier otra modificación

### Verificación de Valor Comercial (VERIFIED)

**La investigación aportó información parcial sobre demanda y competencia, pero todavía no alcanza para validar una oportunidad de producto digital sin evidencias de problemas reales.**

- ✅ Identifica productos digitales demandados (demand area)
- ✅ Muestra plataformas y competidores (competitors area)  
- ❌ NO identifica problemas del mercado (problems area - CRÍTICO)

**Para ser comercialmente útil, la investigación necesita cubrir las 3 áreas.** Sin datos de problems, no se puede:
- Identificar dolores de los emprendedores
- Descubrir oportunidades de solución
- Validar necesidades del mercado

---

*Documento generado el 4 de diciembre de 2026*  
*Research ID: audit-20261204171736*
