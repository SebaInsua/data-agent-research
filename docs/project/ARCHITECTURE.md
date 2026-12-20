# Arquitectura Técnica - Data Agent v1

## Stack Tecnológico Verificado

### Backend y Orquestación
- **LangGraph**: Orquestación de workflows paralelos en grafos dirigidos acíclicos (DAGs)
  - *Fuente*: `agent/app/graph/`
  - *Evidencia*: Estructura de nodos (`planner`, `workers`, `aggregator`, `evaluator`, `report`)
- **Python 3.10+**: Implementación con LangChain y LangGraph
  - *Fuente*: `agent/requirements.txt`

### Búsqueda Web
- **DuckDuckGo** (por defecto): Adaptador principal de búsqueda en el web público
  - *Fuente*: `agent/app/services/research/search_provider.py` → `DuckDuckGoSearchProvider`
  - *Verificado*: Uso exclusivo de snippets (`item.get("body")`), sin descarga de HTML completo
- **Tavily** (alternativa): API opcional si `TAVILY_API_KEY` está configurada
  - *Fuente*: `agent/app/services/research/search_provider.py` → `TavilySearchProvider`
  - *Verificado*: Retorna resultados con título, URL y snippet (`content`)

### Persistencia
- **PostgreSQL**: Base de datos para persistencia vía checkpointer
  - *Fuente*: Configuración implícita en el sistema de checkpointer de LangGraph
  - *Pendiente*: Verificar esquema de tabla en `backend/` para confirmar existencia de historial normalizado

### Modelos LLM
- **Ollama**: Inferencia local de modelos LLM (configurable)
  - *Fuente*: Configuración en `.env` o variables de entorno
  - *Pendiente*: Verificar implementación actual en el código

---

## Componentes del Research Workflow

```
┌─────────────┐     ┌──────────┐     ┌──────────┐     ┌──────────┐     ┌─────────┐
│   Planner   │ →   │ Workers  │ →   │Aggregator│ →   │Evaluator │ →   │ Report  │
└─────────────┘     └──────────┘     └──────────┘     └──────────┘     └─────────┘
```

### Nodo Planner (`agent/app/nodes/research/planner.py`)
- **Función**: Genera consultas de búsqueda deterministas (hardcoded)
- **Verificado**: Usa listas de consultas hardcoded por área (`demand`, `competitors`, `problems`), sin llamadas a LLM
- **Limitación**: No personaliza consultas basándose en contexto dinámico o feedback del usuario

### Nodo Workers (`agent/app/nodes/research/worker.py`)
- **Función**: Ejecuta búsquedas web y clasifica evidencia por tipo
- **Verificado**: 
  - Usa `DuckDuckGoSearchProvider` o `TavilySearchProvider`
  - Solo procesa snippets de resultados (`item.get("body")`), no descarga contenido completo
  - Clasifica cada resultado por área (`demand`, `competitors`, `problems`) y calcula relevancia con umbrales

### Nodo Aggregator (`agent/app/nodes/research/aggregator.py`)
- **Función**: Combina resultados eliminando duplicados por URL
- **Verificado**: 
  - Deduplicación basada en URL (sin fragmentos)
  - Reporta limitaciones si faltan áreas o hay pocos resultados (< 5)

### Nodo Evaluator (`agent/app/nodes/research/evaluator.py`)
- **Función**: Calcula puntuaciones de calidad y cobertura
- **Verificado**: 
  - Puntuaciones miden calidad/cobertura de investigación, **no** demanda comercial, ventas ni rentabilidad
  - Usa métricas: confianza (`confidence`), pertinencia geográfica (`geo_relevance`), diversidad de dominios
  - Incluye advertencia explícita sobre el propósito de las puntuaciones

### Nodo Report (`agent/app/nodes/research/report.py`)
- **Función**: Genera informe final con estado y limitaciones
- **Verificado**: 
  - Incluye advertencias en estado del reporte (`completed`, `completed_with_warnings`, `insufficient_evidence`)
  - No ejecuta acciones comerciales automáticamente

---

## Limitaciones Conocidas (Clasificadas)

### VERIFICADA
- **Solo snippets de DuckDuckGo**: El sistema procesa únicamente los snippets proporcionados por la API (`item.get("body")`), sin descargar el contenido completo de las páginas web.
  - *Referencia*: `search_provider.py`, línea ~67: `body = item.get("body") or item.get("content") or ""`

### VERIFICADA
- **Planner determinista**: Las consultas de búsqueda se generan desde listas hardcoded, sin uso de LLM para personalización dinámica.
  - *Referencia*: `planner.py`, estructura de listas anidadas en `build_research_plan()`

### VERIFICADA
- **Puntuaciones como indicadores de calidad**: Los puntajes calculados miden cobertura y calidad de la investigación, no predicción de demanda comercial, ventas o rentabilidad.
  - *Referencia*: `evaluator.py`, línea ~75: `"Los puntajes miden calidad y cobertura de investigación, no demanda comercial, ventas ni rentabilidad."`

### VERIFICADA
- **Resultados requieren revisión humana**: El sistema incluye advertencias explícitas en el informe final y no ejecuta acciones comerciales automáticamente.
  - *Referencia*: `report.py`, estados `completed_with_warnings` e `insufficient_evidence`

### PARCIALMENTE VERIFICADA
- **Sin historial normalizado en DB**: Existe un checkpointer que usa PostgreSQL, pero no se ha verificado el esquema de tabla para confirmar si hay un historial normalizado de investigaciones.
  - *Referencia*: Configuración implícita del checkpointer; pendiente inspección de `backend/`

### PENDIENTE
- **Uso actual de Ollama**: Se menciona en la configuración pero no se ha verificado su implementación activa en el workflow actual.
  - *Referencia*: `.env.example`, configuración de modelos locales

### DECISION
- **No modificar código fuente**: Acordado explícitamente por el usuario; Qwen Code debe consultar documentación antes de actuar y diferenciar hechos/hipótesis/decisiones.
  - *Referencia*: `QWEN.md`, sección "Restricciones explícitas"

---

## Flujo de Datos

```
Input (market, segment, geography) 
    → Planner (genera consultas hardcoded) 
    → Workers (búsqueda web con DuckDuckGo/Tavily) 
    → Aggregator (deduplicación por URL) 
    → Evaluator (puntuaciones de calidad) 
    → Report (informe con advertencias)
```

---

*Esta documentación refleja el estado verificado del sistema v1. No se incluyen funcionalidades propuestas sin evidencia en el código.*
