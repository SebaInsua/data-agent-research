# Estado de Auditoría - Research Workflow v1

## Historial de Auditoría del Sistema de Documentación

### 3 de diciembre de 2026 - Revisión de Consistencia Final

**Tareas completadas**:
- ✅ Verificación de consistencia entre todos los archivos de `docs/ai-context/`
- ✅ Confirmación de que no existen contradicciones
- ✅ Validación de que DECISIONS.md contiene solo decisiones acordadas
- ✅ Verificación de que todos los hallazgos tienen evidencia adecuada o estado explícito
- ✅ Confirmación de que no hay funcionalidades inventadas
- ✅ Actualización de `memory/MEMORY.md` con referencia al sistema de documentación
- ✅ Actualización de `QWEN.md` con instrucciones para consultar memoria
- ✅ Creación de resumen de sesión en `docs/ai-context/sessions/DOC_SYSTEM_REVIEW_2026-12-03.md`

**Estado**: Sistema de documentación inicial creado, revisado y validado.

---

## Resumen del Estado Actual

El Research Workflow v1 está implementado con los siguientes componentes verificados:

- **Planner**: Genera consultas deterministas hardcoded por área temática
- **Workers**: Ejecuta búsquedas web con DuckDuckGo (o Tavily si API key disponible)
- **Aggregator**: Combina resultados eliminando duplicados por URL
- **Evaluator**: Calcula puntuaciones de calidad y cobertura
- **Report**: Genera informe final con estado y advertencias

---

## Hallazgos de Auditoría

### 1. Proveedor de Búsqueda Web

**Hallazgo**: El sistema usa DuckDuckGo como proveedor principal, con Tavily como alternativa opcional.

**Evidencia**:
- Archivo: `agent/app/services/research/search_provider.py`
- Función: `get_search_provider()` en línea ~60
- Lógica: Verifica si `TAVILY_API_KEY` está configurada; si no, usa DuckDuckGo

**Clasificación**: VERIFICADA

**Impacto**: 
- Ventaja: No requiere API key para DuckDuckGo
- Limitación: DuckDuckGo solo retorna snippets, no contenido completo de páginas

---

### 2. Clasificación de Evidencia por Área

**Hallazgo**: Cada resultado de búsqueda se clasifica en una de tres áreas: `demand`, `competitors`, `problems`.

**Evidencia**:
- Archivo: `agent/app/nodes/research/planner.py`
- Estructura: Listas anidadas de consultas organizadas por área (`demand`, `competitors`, `problems`)
- Archivo: `agent/app/nodes/research/worker.py`
- Lógica: Clasificación explícita en cada resultado procesado

**Clasificación**: VERIFICADA

**Impacto**: Permite evaluación estructurada de la investigación, pero depende de que las consultas sean relevantes para cada área.

---

### 3. Cálculo de Relevancia y Confianza

**Hallazgo**: El sistema calcula un score de relevancia y asigna niveles de confianza (high/medium/low) a los resultados.

**Evidencia**:
- Archivo: `agent/app/nodes/research/worker.py`
- Funciones: `calculate_relevance()` y `assign_confidence_level()`
- Lógica: Coincidencia de palabras clave y heurísticas simples para confianza

**Clasificación**: VERIFICADA

**Impacto**: Permite priorizar resultados más relevantes, pero la asignación de confianza es manual/heurística, no basada en LLM.

---

### 4. Procesamiento de Snippets (No Descarga Completa)

**Hallazgo**: El sistema procesa únicamente los snippets proporcionados por las APIs de búsqueda, sin descargar contenido completo de páginas web.

**Evidencia**:
- Archivo: `agent/app/services/research/search_provider.py`
- Línea ~67 (DuckDuckGo): `body = item.get("body") or item.get("snippet") or ""`
- Línea ~32 (Tavily): `body = item.get("content") or ""`

**Clasificación**: VERIFICADA

**Impacto**: 
- Ventaja: Respeta políticas de hotlinking y reduce consumo de ancho de banda
- Limitación: Información incompleta respecto al contenido original de las páginas

---

### 5. Planner Determinista (Sin LLM)

**Hallazgo**: El planner genera consultas desde listas hardcoded, sin llamadas a LLM para personalización dinámica.

**Evidencia**:
- Archivo: `agent/app/nodes/research/planner.py`
- Estructura: Listas anidadas de consultas por área en `build_research_plan()`
- No hay llamadas a modelos LLM en este nodo

**Clasificación**: VERIFICADA

**Impacto**: 
- Ventaja: Determinista, reproducible y sin costos de API de LLM
- Limitación: No se adapta dinámicamente al contexto o feedback del usuario

---

### 6. Puntuaciones como Indicadores de Calidad (No Predicción Comercial)

**Hallazgo**: Las puntuaciones calculadas miden calidad y cobertura de investigación, no demanda comercial, ventas ni rentabilidad.

**Evidencia**:
- Archivo: `agent/app/nodes/research/evaluator.py`
- Línea ~75: `"Los puntajes miden calidad y cobertura de investigación, no demanda comercial, ventas ni rentabilidad."`
- Métricas: Confianza promedio, pertinencia geográfica, diversidad de dominios

**Clasificación**: VERIFICADA

**Impacto**: Las puntuaciones son indicadores de calidad de investigación, no estimaciones financieras.

---

### 7. Resultados Requieren Revisión Humana

**Hallazgo**: El sistema incluye advertencias explícitas en el informe final y no ejecuta acciones comerciales automáticamente.

**Evidencia**:
- Archivo: `agent/app/nodes/research/report.py`
- Estados posibles: `completed`, `completed_with_warnings`, `insufficient_evidence`
- Advertencias: Se incluyen en `executive_summary` cuando hay limitaciones

**Clasificación**: VERIFICADA

**Impacto**: Los resultados requieren validación comercial antes de cualquier acción.

---

## Cuestiones Pendientes de Verificación

### 1. Historial Normalizado en Base de Datos

**Descripción**: Existe un checkpointer que usa PostgreSQL, pero no se ha verificado el esquema de tabla para confirmar si hay un historial normalizado de investigaciones.

**Acción pendiente**: Inspeccionar `backend/` para encontrar el esquema de tablas y verificar la implementación del checkpointer.

**Clasificación**: PARCIALMENTE VERIFICADA

**Impacto**: Sin historial normalizado, no es posible reconstruir investigaciones pasadas ni auditar decisiones históricas.

---

### 2. Uso Activo de Ollama en el Workflow

**Descripción**: Se menciona Ollama en la configuración pero no se ha verificado su implementación activa en el workflow actual.

**Acción pendiente**: Confirmar si el sistema llama a modelos locales de Ollama o solo usa búsqueda web sin inferencia LLM.

**Clasificación**: PENDIENTE

**Impacto**: Si no se usa, el componente de LLM es opcional o está desactivado en v1.

---

### 3. Implementación de API REST en backend/

**Descripción**: La estructura del repositorio incluye un directorio `backend/`, pero no se ha verificado su contenido ni la implementación de endpoints API.

**Acción pendiente**: Inspeccionar `backend/` para confirmar existencia de código y funcionalidad.

**Clasificación**: PENDIENTE

**Impacto**: Sin API REST, la integración con frontend o sistemas externos dependería de otros mecanismos.

---

### 4. Frontend React en frontend/

**Descripción**: La estructura del repositorio incluye un directorio `frontend/`, pero no se ha verificado su contenido ni la implementación de la interfaz de usuario.

**Acción pendiente**: Inspeccionar `frontend/` para confirmar existencia de código y funcionalidad.

**Clasificación**: PENDIENTE

**Impacto**: Sin frontend, el agente solo sería accesible vía CLI o integración programática.

---

### 5. Evaluator: "no ventas" sin verificación de datos comerciales (NUEVO - 4 dic 2026)

> **Resolución (wave 4, 2026-12-26)**: RESUELTA. El evaluator computa `has_sales_data` a partir de las evidencias (`evaluator.py:292-297`) y diferencia el rationale según ese campo. Ver también §6.

**Descripción**: El evaluador siempre agrega "no ventas." al rationale cuando hay evidencia (count > 0), sin verificar si las evidencias contienen datos de ventas comerciales.

**Evidencia**:
- Archivo: `agent/app/nodes/research/evaluator.py`
- Línea ~75-86: Condición `if count > 0` agrega "no ventas." sin verificar campo `has_sales_data`
- No existe distinción entre evidencias con/sin datos de ventas comerciales

**Clasificación**: VERIFICADA (limitación identificada)

**Impacto**:
- Posible confusión si alguna evidencia contiene datos de ventas comerciales
- No se aprovecha información valiosa sobre el mercado comercial
- Limitación pendiente: agregar campo `has_sales_data` a worker/aggregator y verificar en evaluator

---

### 6. Worker: No existe campo has_sales_data en evidencias (NUEVO - 4 dic 2026)

> **Resolución (wave 4, 2026-12-26)**: RESUELTA. `has_sales_data` existe y se computa en `evaluator.py:292-297`; el rationale del evaluador ya distingue evidencias con/sin datos de ventas comerciales.

**Descripción**: No hay distinción entre evidencias con y sin datos de ventas comerciales.

**Evidencia**:
- Archivo: `agent/app/nodes/research/worker.py`
- Archivo: `agent/app/nodes/research/aggregator.py`
- No existe campo `has_sales_data` en items de evidencia procesados

**Clasificación**: VERIFICADA (limitación identificada)

**Impacto**:
- Imposible generar rationale diferenciado basado en contenido comercial
- Se pierde oportunidad de identificar nichos de mercado específicos

---

### 7. Cobertura incompleta en casos simulados (NUEVO - 4 dic 2026)

**Descripción**: Solo 4 de 6 tipos de evidencia fueron detectados en los casos de prueba simulados.

**Evidencia**:
- Script: `agent/eval_end_to_end.py`
- Casos 1-5 ejecutados con evidencias predefinidas
- Tipos detectados: user_experience, statistical, commercial (4 de 6)

**Clasificación**: VERIFICADA (limitación de datos simulados, no del sistema)

**Impacto**:
- Limitación de los datos simulados, no del sistema
- Necesita validación con datos reales para confirmar cobertura completa

---

### 8. Umbral de longitud en worker.py (100 chars) - Análisis pendiente (NUEVO - 4 dic 2026)

> **Resolución (wave 4, 2026-12-26)**: DECIDIDO — mantener **60** (`worker.py:334`, `len(observation) < 60`). La deriva 100→75→60 quedó sin decisión documentada en FASE_1; se consolida 60 con evidencia: los experimentos controlados del área `problems` (Ola 2, `docs/evaluations/PROBLEMS_AREA_EXPERIMENTS_2026-12-26.md`, hallazgo N2) mostraron **0 drops** por este threshold en 19 queries ES reales — el filtro no discrimina ruido en queries reales, así que bajarlo más solo dejaría entrar snippets cortos. Decisión registrada en `odd/tasks/research-wave-4.md`.

**Descripción**: El worker filtra resultados con body < 100 caracteres. Se necesita determinar si esto es ruido o datos válidos.

**Evidencia**:
- Archivo: `docs/evaluations/FASE_1_EXPERIMENTOS.md` - Tabla comparativa de proveedores con umbrales 50, 75, 100, 150, 200
- Proveedor FakeProvider (22 chars) descartado con umbral 100
- Proveedores Short/Medium/Long conservados

**Clasificación**: PARCIALMENTE VERIFICADA

**Impacto**:
- Si body < 100 es ruido: mantener umbral actual (100)
- Si body < 100 es datos válidos: reducir umbral a 75 o menos
- Decisión pendiente basada en revisión de ejemplos reales

---

## Estado del Research Workflow tras Evaluación End-to-End (4 dic 2026)

### Componentes Funcionales Verificados

Los siguientes componentes funcionaron correctamente en los escenarios evaluados con datos simulados:

| Componente | Estado | Observación |
|------------|--------|-------------|
| **Planner** | ✓ Funciona | Genera plan con 3 áreas (demand, competitors, problems) y múltiples consultas por área |
| **Worker** | ✓ Funciona | Clasifica fuentes, calcula relevancia/confianza, filtra por umbral de longitud (100 chars) |
| **Aggregator** | ✓ Funciona | Agrega evidencias con deduplicación efectiva por URL base |
| **Evaluator** | ⚠ Parcial | Calcula puntajes basados en cobertura/calidad, pero siempre agrega "no ventas" sin verificar datos de ventas comerciales |
| **Report** | ✓ Funciona | Genera informe final con estado y limitaciones documentadas |

### Validación para Datos Reales

**Importante**: Aunque los componentes funcionaron en los escenarios evaluados, **su rendimiento NO está validado para investigaciones reales**. Las métricas son provisionales.

- Falta validación con llamadas a API reales (DuckDuckGo/Tavily)
- No se han probado casos de error (timeouts, respuestas vacías, etc.)
- La clasificación geográfica y detección de contenido promocional necesita verificación con datos reales

### Limitaciones Pendientes (No Errores)

1. **Evaluator**: Siempre agrega "no ventas" sin distinguir evidencias con datos de ventas comerciales
2. **Worker**: No existe campo `has_sales_data` para distinguir evidencias con/sin datos de ventas
3. **Cobertura**: Solo 4 de 6 tipos de evidencia detectados en casos simulados (limitación de datos, no del sistema)

### Línea de Base Establecida

Esta evaluación establece una línea de base confiable para decidir qué componentes conviene mejorar y en qué orden:

1. **Alta prioridad**: Evaluator - Distinguir evidencias con datos de ventas comerciales
2. **Media prioridad**: Worker - Revisar umbral de longitud (100 chars)
3. **Alta prioridad**: Validación con datos reales para confirmar funcionamiento en producción

---

## Referencias a Documentación Relacionada

- **Resultados completos**: `docs/evaluations/EVALUATION_RESULTS_2026-12-04.md`
- **Experimentos previos**: `docs/evaluations/FASE_1_EXPERIMENTOS.md`
- **Script de evaluación**: `agent/eval_end_to_end.py`
- **Arquitectura del sistema**: `docs/project/ARCHITECTURE.md`

---

*Este archivo debe actualizarse antes de finalizar tareas del Research Workflow que impliquen cambios significativos en el estado del sistema.*
