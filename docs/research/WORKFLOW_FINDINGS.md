# Hallazgos y Problemas Conocidos - Research Workflow v1

## Hallazgos Comprobados que Requieren Atención

### 1. Limitación de Snippets en Búsqueda Web

**Descripción**: El sistema procesa únicamente los snippets proporcionados por las APIs de búsqueda (DuckDuckGo o Tavily), sin descargar contenido completo de páginas web.

**Evidencia**:
- Archivo: `agent/app/services/research/search_provider.py`
- Línea ~67 (DuckDuckGo): `body = item.get("body") or item.get("snippet") or ""`
- Línea ~32 (Tavily): `body = item.get("content") or ""`

**Clasificación**: VERIFICADA

**Impacto**: La información es incompleta respecto al contenido original de las páginas. No se puede extraer contexto completo ni verificar afirmaciones que requieran lectura completa.

---

### 2. Planner Determinista sin Personalización Dinámica

**Descripción**: El planner genera consultas desde listas hardcoded, sin llamadas a LLM para personalización dinámica basada en contexto o feedback del usuario.

**Evidencia**:
- Archivo: `agent/app/nodes/research/planner.py`
- Estructura: Listas anidadas de consultas por área en `build_research_plan()`
- No hay llamadas a modelos LLM en este nodo

**Clasificación**: VERIFICADA

**Impacto**: Las consultas no se adaptan dinámicamente al contexto específico del mercado objetivo. No incorpora feedback iterativo del usuario durante la investigación.

---

### 3. Puntuaciones no Predicen Demanda Comercial

**Descripción**: Las puntuaciones calculadas por el evaluator miden calidad y cobertura de investigación, no demanda comercial, ventas ni rentabilidad.

**Evidencia**:
- Archivo: `agent/app/nodes/research/evaluator.py`
- Línea ~75: `"Los puntajes miden calidad y cobertura de investigación, no demanda comercial, ventas ni rentabilidad."`

**Clasificación**: VERIFICADA

**Impacto**: Los usuarios pueden malinterpretar las puntuaciones como indicadores de viabilidad comercial. No hay predicción de métricas financieras (ARR, CAC, LTV, etc.).

---

### 4. Resultados Requieren Revisión Humana

**Descripción**: El sistema incluye advertencias explícitas en el informe final y no ejecuta acciones comerciales automáticamente.

**Evidencia**:
- Archivo: `agent/app/nodes/research/report.py`
- Estados posibles: `completed`, `completed_with_warnings`, `insufficient_evidence`
- Advertencias: Se incluyen en `executive_summary` cuando hay limitaciones

**Clasificación**: VERIFICADA

**Impacto**: Los resultados requieren validación comercial antes de cualquier acción. No hay automatización de decisiones de inversión o lanzamiento de productos.

---

### 5. Evaluator: "no ventas" sin verificación de datos comerciales (NUEVO - 4 dic 2026)

**Descripción**: El evaluador siempre agrega "no ventas." al rationale cuando hay evidencia, sin verificar si las evidencias contienen datos de ventas comerciales.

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

## Dudas Pendientes de Investigación

### 1. ¿Existe Historial Normalizado en Base de Datos?

**Descripción**: Existe un checkpointer que usa PostgreSQL, pero no se ha verificado el esquema de tabla para confirmar si hay un historial normalizado de investigaciones.

**Acción pendiente**: Inspeccionar `backend/` para encontrar el esquema de tablas y verificar la implementación del checkpointer.

**Clasificación**: PARCIALMENTE VERIFICADA

**Impacto**: Sin historial normalizado, no es posible reconstruir investigaciones pasadas ni auditar decisiones históricas.

---

### 2. ¿Se Usa Ollama en el Workflow Actual?

**Descripción**: Se menciona Ollama en la configuración pero no se ha verificado su implementación activa en el workflow actual.

**Acción pendiente**: Confirmar si el sistema llama a modelos locales de Ollama o solo usa búsqueda web sin inferencia LLM.

**Clasificación**: PENDIENTE

**Impacto**: Si no se usa, el componente de LLM es opcional o está desactivado en v1.

---

### 3. ¿Existe Implementación de API REST en backend/?

**Descripción**: La estructura del repositorio incluye un directorio `backend/`, pero no se ha verificado su contenido ni la implementación de endpoints API.

**Acción pendiente**: Inspeccionar `backend/` para confirmar existencia de código y funcionalidad.

**Clasificación**: PENDIENTE

**Impacto**: Sin API REST, la integración con frontend o sistemas externos dependería de otros mecanismos.

---

### 4. ¿Existe Implementación de Frontend en frontend/?

**Descripción**: La estructura del repositorio incluye un directorio `frontend/`, pero no se ha verificado su contenido ni la implementación de la interfaz de usuario.

**Acción pendiente**: Inspeccionar `frontend/` para confirmar existencia de código y funcionalidad.

**Clasificación**: PENDIENTE

**Impacto**: Sin frontend, el agente solo sería accesible vía CLI o integración programática.

---

### 5. Umbral de longitud en worker.py (100 chars) - Análisis pendiente (NUEVO - 4 dic 2026)

**Descripción**: El worker filtra resultados con body < 100 caracteres. Se necesita determinar si esto es ruido o datos válidos.

**Evidencia**:
- Archivo: `docs/evaluations/FASE_1_EXPERIMENTOS.md` - Tabla comparativa de proveedores con umbrales 50, 75, 100, 150, 200
- Proveedor FakeProvider (22 chars) descartado con umbral 100
- Proveedores Short/Medium/Long conservados

**Acción pendiente**: Revisar ejemplos reales de resultados con body < 100 chars para decidir si mantener o reducir umbral.

**Clasificación**: PARCIALMENTE VERIFICADA

**Impacto**:
- Si body < 100 es ruido: mantener umbral actual (100)
- Si body < 100 es datos válidos: reducir umbral a 75 o menos
- Decisión pendiente basada en revisión de ejemplos reales

---

## Referencias a Documentación Relacionada

- **Resultados completos de evaluación**: `docs/evaluations/EVALUATION_RESULTS_2026-12-04.md`
- **Experimentos previos sobre umbral de worker y rationale**: `docs/evaluations/FASE_1_EXPERIMENTOS.md` (ubicación correcta: docs/ai-context/, no en memory/)
- **Estado de auditoría del workflow**: `docs/ai-context/research/AUDIT_STATUS.md`
- **Script de evaluación**: `agent/eval_end_to_end.py`

---

*Este archivo debe actualizarse cuando se resuelvan dudas pendientes.*
