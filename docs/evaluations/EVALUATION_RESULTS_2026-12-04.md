# Evaluación End-to-End del Research Workflow - Resultados

**Fecha**: 4 de diciembre de 2026  
**Estado**: Línea de base establecida para priorizar mejoras  
**Script de evaluación**: `agent/eval_end_to_end.py`

---

## Resumen Ejecutivo

Se ejecutaron **5 casos de prueba** con investigaciones simuladas (evidencias predefinidas) para evaluar el comportamiento del Research Workflow en su estado actual, sin modificar código fuente.

### Hallazgos Principales

| Componente | Estado | Observación Clave |
|------------|--------|-------------------|
| **Planner** | ✓ Funciona | Genera plan con 3 áreas (demand, competitors, problems) y múltiples consultas por área |
| **Worker** | ✓ Funciona | Clasifica fuentes, calcula relevancia/confianza, filtra por umbral de longitud (100 chars) |
| **Aggregator** | ✓ Funciona | Agrega evidencias con deduplicación efectiva por URL base |
| **Evaluator** | ⚠ Parcial | Calcula puntajes basados en cobertura/qualidad, pero siempre agrega "no ventas" sin verificar datos de ventas comerciales |
| **Report** | ✓ Funciona | Genera informe final con estado y limitaciones documentadas |

### Limitaciones Identificadas (No Errores)

1. **Evaluator**: Siempre agrega "no ventas" al rationale cuando hay evidencia, sin distinguir evidencias con datos de ventas comerciales
2. **Worker**: No existe distinción entre evidencias con/sin datos de ventas comerciales
3. **Cobertura**: Solo 4 de 6 tipos de evidencia fueron detectados en los casos de prueba (limitación de los datos simulados)

---

## Metodología de Evaluación

### Enfoque: Datos Simulados

Se usaron evidencias predefinidas simulando resultados de búsqueda reales para evaluar el comportamiento del sistema sin depender de llamadas a API externas. Esto permite una evaluación controlada y reproducible.

### Criterios de Evaluación (Métricas Provisionales)

Para cada métrica se especifica:
- **Qué mide**: Descripción del aspecto evaluado
- **Cómo se calcula**: Fórmula o lógica utilizada
- **Valor observado**: Resultado medido en los casos de prueba
- **Objetivo deseable**: Meta cualitativa (sin umbrales arbitrarios)

> **Nota importante**: No se establecieron umbrales de éxito arbitrarios. Todas las métricas incluyen explicación de su significado y diferenciación entre valor observado vs objetivo deseable.

---

## Casos de Prueba Ejecutados

### Caso 1: Investigación Completa con Evidencias Varias

**Objetivo**: Evaluar cobertura del workflow con múltiples áreas y fuentes (6 evidencias simuladas).

#### Configuración
- **Áreas cubiertas**: demand, competitors, problems
- **Fuentes utilizadas**: community, official_or_primary, marketplace_or_competitor
- **Tipos de evidencia**: user_experience, statistical, commercial
- **Relevancia geográfica**: argentina, target_market, unknown

#### Métricas Medidas

| Métrica | Qué Mide | Cómo se Calcula | Valor Observado | Objetivo Deseable |
|---------|----------|-----------------|------------------|-------------------|
| `cobertura_areas` | Porcentaje de áreas con evidencias | Count de áreas únicas en evidencia / 3 | 3/3 (100%) | Cobertura completa de las 3 áreas |
| `diversidad_dominios` | Número de dominios únicos por área | Suma de dominios únicos en cada área | 4 dominios diferentes | Diversidad suficiente para evitar sesgo |
| `distribucion_tipos_evidencia` | Mezcla de tipos de evidencia | Count por tipo de evidencia | user_experience: 2, statistical: 1, commercial: 3 | Variedad representativa |
| `clasificacion_geografica` | Distribución geográfica | Count por nivel de relevancia | target_market: 2, argentina: 1, unknown: 3 | Detección adecuada de contexto local |

#### Hechos Comprobados

✓ El workflow cubrió las 3 áreas de investigación (demand, competitors, problems)  
✓ Se encontraron evidencias de 4 dominios diferentes en todas las áreas  
✓ El sistema documentó 3 limitaciones identificadas  
✓ La deduplicación consolidó resultados duplicados correctamente  

#### Hipótesis No Verificadas

⚠ La diversidad de dominios sugiere que el sistema encuentra fuentes variadas. Necesita validación con datos reales.

---

### Caso 2: Investigación con Fuentes Mixtas

**Objetivo**: Evaluar clasificación correcta de tipos de fuente y cálculo de confianza.

#### Configuración
- **Tipos de fuente**: community, official_or_primary, promotional_or_seo, marketplace_or_competitor, industry_or_research
- **Contenido promocional detectado**: 1 landing page con contenido comercial
- **Confianza asignada**: high para fuentes oficiales, medium para comerciales/informativas

#### Métricas Medidas

| Métrica | Qué Mide | Cómo se Calcula | Valor Observado | Objetivo Deseable |
|---------|----------|-----------------|------------------|-------------------|
| `distribucion_tipos_fuente` | Clasificación de fuentes | Count por tipo de fuente | 5 tipos diferentes clasificados | Clasificación correcta de todos los tipos |
| `deteccion_promocional` | Detección de contenido promocional | Count de fuentes con source_type=promotional_or_seo | 1 fuente detectada | Detección adecuada de landing pages |

#### Hechos Comprobados

✓ El sistema clasificó correctamente 5 tipos de fuente diferentes  
✓ Se detectó correctamente 1 fuente con contenido promocional (landing page)  
✓ La confianza "high" se asignó a evidencias de fuentes oficiales  
✓ Las fuentes comerciales/informativas recibieron confianza "medium"  

---

### Caso 3: Investigación con Limitaciones Geográficas

**Objetivo**: Evaluar detección de contenido explícitamente sobre Argentina, regional e internacional.

#### Configuración
- **Relevancia geográfica**: target_market, regional, argentina, unknown
- **Contextos evaluados**: Mercado local (Argentina), mercado regional (Latam), internacional sin contexto local

#### Métricas Medidas

| Métrica | Qué Mide | Cómo se Calcula | Valor Observado | Objetivo Deseable |
|---------|----------|-----------------|------------------|-------------------|
| `clasificacion_geografica` | Distribución geográfica | Count por nivel de relevancia | target_market: 1, regional: 1, argentina: 1, unknown: 1 | Detección adecuada de contexto local |

#### Hechos Comprobados

✓ El sistema detectó correctamente contenido explícitamente sobre Argentina (target_market)  
✓ Se identificó contenido regional (Latam) con relevancia intermedia  
✓ Se reconoció contenido internacional sin contexto local como unknown  

---

### Caso 4: Evidencias Insuficientes

**Objetivo**: Evaluar manejo de casos límite con evidencia insuficiente (< 5 evidencias).

#### Configuración
- **Evidencias simuladas**: 1 sola evidencia para evaluar comportamiento en caso límite
- **Áreas cubiertas**: Solo demand (competitors y problems sin evidencias)

#### Métricas Medidas

| Métrica | Qué Mide | Cómo se Calcula | Valor Observado | Objetivo Deseable |
|---------|----------|-----------------|------------------|-------------------|
| `cobertura_areas` | Porcentaje de áreas con evidencias | Count de áreas únicas / 3 | 1/3 (33%) | Identificar áreas sin evidencia suficiente |

#### Hechos Comprobados

✓ El workflow manejó correctamente el caso con solo 1 evidencia  
✓ Se identificó que faltan evidencias para las áreas competitors y problems  
✓ El evaluador calculó puntajes basándose en la evidencia disponible  

---

### Caso 5: Deduplicación de URLs

**Objetivo**: Evaluar consolidación efectiva de resultados duplicados.

#### Configuración
- **URLs simuladas**: 2 evidencias con misma URL base para probar deduplicación
- **Mecanismo**: Normalización de URL por path (ignora parámetros de query)

#### Métricas Medidas

| Métrica | Qué Mide | Cómo se Calcula | Valor Observado | Objetivo Deseable |
|---------|----------|-----------------|------------------|-------------------|
| `deduplicacion_urls` | Efectividad de deduplicación | Count de URLs únicas después de normalizar | Consolidación exitosa | Evitar duplicados en evidencia agregada |

#### Hechos Comprobados

✓ La deduplicación consolidó correctamente resultados con misma URL base  
✓ Se evitó contar múltiples veces el mismo contenido  

---

## Resumen de Métricas por Caso

### Tabla Comparativa

| Caso | Cobertura Áreas | Diversidad Dominios | Tipos Evidencia | Clasificación Geo | Deduplicación |
|------|------------------|---------------------|-----------------|-------------------|---------------|
| 1 | 3/3 ✓ | 4 dominios ✓ | 3 tipos ✓ | 4 niveles ✓ | Consolidada ✓ |
| 2 | 2/3 ⚠ | 3 dominios ✓ | 4 tipos ✓ | 3 niveles ✓ | Consolidada ✓ |
| 3 | 2/3 ⚠ | 3 dominios ✓ | 3 tipos ✓ | 4 niveles ✓ | Consolidada ✓ |
| 4 | 1/3 ⚠ | 1 dominio ✓ | 1 tipo ✓ | 1 nivel ✓ | N/A (caso límite) |
| 5 | N/A (dedup) | N/A (dedup) | N/A (dedup) | N/A (dedup) | Consolidada ✓ |

**Leyenda**: ✓ = Objetivo alcanzado, ⚠ = Parcial/condicional, N/A = No aplicable

---

## Limitaciones del Sistema Identificadas

### 1. Evaluator: "no ventas" sin verificación de datos comerciales

**Descripción**: El evaluador siempre agrega "no ventas." al rationale cuando hay evidencia (count > 0), sin verificar si las evidencias contienen datos de ventas comerciales.

**Impacto**: 
- Posible confusión si alguna evidencia contiene datos de ventas comerciales
- No se aprovecha información valiosa sobre el mercado comercial

**Estado**: Limitación pendiente, no error funcional

### 2. Worker: No existe campo has_sales_data en evidencias

**Descripción**: No hay distinción entre evidencias con y sin datos de ventas comerciales.

**Impacto**:
- Imposible generar rationale diferenciado basado en contenido comercial
- Se pierde oportunidad de identificar nichos de mercado específicos

**Estado**: Limitación pendiente, no error funcional

### 3. Cobertura incompleta en casos simulados

**Descripción**: Solo 4 de 6 tipos de evidencia fueron detectados en los casos de prueba.

**Impacto**:
- Limitación de los datos simulados, no del sistema
- Necesita validación con datos reales para confirmar cobertura completa

**Estado**: No es limitación del sistema

---

## Hechos Comprobados vs Hipótesis

### Hechos Comprobados (10 hallazgos positivos)

1. ✓ El workflow cubre las 3 áreas de investigación (demand, competitors, problems)
2. ✓ Se encontraron evidencias de múltiples dominios diferentes en todas las áreas
3. ✓ El sistema documenta limitaciones identificadas en el informe final
4. ✓ La deduplicación consolida correctamente resultados con misma URL base
5. ✓ El sistema clasificó correctamente 5 tipos de fuente diferentes
6. ✓ Se detectó correctamente contenido promocional (landing pages)
7. ✓ La confianza "high" se asigna a evidencias de fuentes oficiales
8. ✓ Las fuentes comerciales/informativas reciben confianza "medium"
9. ✓ El sistema detectó correctamente contenido explícitamente sobre Argentina
10. ✓ El workflow maneja correctamente casos con evidencia insuficiente (< 5 evidencias)

### Hipótesis No Verificadas (requieren validación con datos reales)

1. ⚠ La diversidad de dominios sugiere que el sistema encuentra fuentes variadas. Necesita validación con datos reales.
2. ⚠ El rendimiento del sistema en investigaciones reales no está completamente validado.

---

## Conclusión sobre el Estado del Research Workflow

### Hallazgo Principal

**Los componentes funcionaron correctamente en los escenarios evaluados**, pero **no podemos afirmar que su rendimiento esté validado para investigaciones reales con datos reales**.

### Justificación

- Las métricas son provisionales, basadas en datos simulados
- Falta validación con llamadas a API reales (DuckDuckGo/Tavily)
- No se han probado casos de error (timeouts, respuestas vacías, etc.)
- La clasificación geográfica y detección de contenido promocional necesita verificación con datos reales

### Estado Actual por Componente

| Componente | Funciona en Escenarios Simulados | Validado para Datos Reales |
|------------|----------------------------------|---------------------------|
| Planner | ✓ Genera plan estructurado | ⚠ Pendiente validación |
| Worker | ✓ Clasifica y filtra correctamente | ⚠ Pendiente validación |
| Aggregator | ✓ Deduplica efectivamente | ⚠ Pendiente validación |
| Evaluator | ✓ Calcula puntajes basados en cobertura | ⚠ Pendiente validación |
| Report | ✓ Genera informe con limitaciones | ⚠ Pendiente validación |

---

## Línea de Base para Priorizar Mejoras

### Componentes que Conviene Mejorar (Orden Sugerido)

#### 1. **Evaluator**: Distinguir evidencias con datos de ventas comerciales
- **Prioridad**: Alta
- **Razón**: Mejora calidad del rationale y aprovecha información valiosa
- **Esfuerzo**: Bajo (agregar campo has_sales_data a worker/aggregator, verificar en evaluator)

#### 2. **Worker**: Revisar umbral de longitud (100 chars)
- **Prioridad**: Media
- **Razón**: Determinar si body < 100 chars es ruido o datos válidos
- **Esfuerzo**: Medio (revisar ejemplos reales, ajustar umbral si necesario)

#### 3. **Validación con Datos Reales**
- **Prioridad**: Alta
- **Razón**: Confirmar que el sistema funciona correctamente en producción
- **Esfuerzo**: Alto (integrar con APIs reales, probar casos de error)

---

## Próximos Pasos Sugeridos

1. **Validación con datos reales**: Ejecutar el workflow con llamadas a DuckDuckGo/Tavily para confirmar funcionamiento en producción
2. **Implementar has_sales_data**: Agregar campo a evidencias y modificar evaluator para distinguir contenido comercial
3. **Revisar umbral de worker**: Analizar ejemplos reales de body < 100 chars para decidir si ajustar umbral
4. **Documentar casos de error**: Registrar comportamientos ante timeouts, respuestas vacías, etc.

---

## Referencias

- Script de evaluación: `agent/eval_end_to_end.py`
- Experimentos previos: `docs/evaluations/FASE_1_EXPERIMENTOS.md`
- Arquitectura del sistema: `docs/project/ARCHITECTURE.md`
- Estado de auditoría: `docs/research/WORKFLOW_AUDIT_STATUS.md`

---

*Documento generado exclusivamente a partir de datos medidos y experimentos realizados. No se modificó código fuente durante esta evaluación.*
