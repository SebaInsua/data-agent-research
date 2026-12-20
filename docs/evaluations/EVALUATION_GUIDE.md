# Guía de Evaluación End-to-End del Research Workflow

**Fecha**: 4 de diciembre de 2026  
**Estado**: Lista para ejecución con proveedores reales (DuckDuckGo y Tavily)

---

## Resumen Ejecutivo

Esta guía detalla cómo preparar y ejecutar la primera investigación real del Research Workflow utilizando los proveedores de búsqueda reales: **DuckDuckGo** (sin API key, por defecto) y **Tavily** (requiere API key).

### Arquitectura Confirmada

- **Agent**: Servicio independiente que puede ejecutarse sin el backend
- **Backend**: Opcional para pruebas del Research Workflow
- **Proveedores de búsqueda**: DuckDuckGo (fallback automático) o Tavily (si hay API key)
- **Persistencia**: MemorySaver por defecto (para pruebas rápidas), PostgreSQL opcional

---

## 1. Estructura del Proyecto

```
C:\Users\sebas\Documents\ProjectTest\data-agent-research-v1\data-agent\
├── agent/                    # Servicio independiente del Research Workflow
│   ├── app/
│   │   ├── api/routes/
│   │   │   └── research.py  # Endpoint POST /research/run
│   │   ├── core/config.py   # Configuración (TAVILY_API_KEY opcional)
│   │   ├── schemas/research.py  # Schemas Pydantic
│   │   ├── services/research/search_provider.py  # Implementación de proveedores
│   │   └── graph/research/graph.py  # Construcción del grafo LangGraph
│   ├── requirements.txt     # Dependencias (incluye tavily-python, ddgs)
│   └── .env.example         # Plantilla de variables de entorno
├── backend/                 # API REST (opcional para pruebas del Research Workflow)
└── docs/ai-context/         # Documentación persistente
```

---

## 2. Comandos para Levantar el Agent

### Paso 1: Navegar al directorio del agent

```cmd
cd C:\Users\sebas\Documents\ProjectTest\data-agent-research-v1\data-agent\agent
```

### Paso 2: Crear archivo `.env` con configuración

Crea un archivo `.env` en el directorio `agent/`:

```cmd
cd C:\Users\sebas\Documents\ProjectTest\data-agent-research-v1\data-agent\agent
copy .env.example .env
```

Edita `.env` con:

```env
OLLAMA_URL=http://localhost:11434/api/chat
OLLAMA_MODEL=qwen3.5:9b

# Opcional: Usa Tavily si tienes API key, sino DuckDuckGo (fallback automático)
TAVILY_API_KEY=your-api-key-here

# PostgreSQL opcional para persistencia (usa MemorySaver por defecto en pruebas)
DATABASE_URL=postgresql://user:password@localhost:5432/name-database-here
```

**Para pruebas rápidas sin PostgreSQL**: Deja `DATABASE_URL` vacío o comenta la línea. El sistema usará `MemorySaver` por defecto.

### Paso 3: Instalar dependencias (si no están ya instaladas)

```cmd
pip install -r requirements.txt
```

**Nota**: Según las restricciones del usuario, NO se deben instalar dependencias en esta fase. Asumimos que ya están instaladas.

### Paso 4: Iniciar el agent con uvicorn

```cmd
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Resultado esperado**: El servidor escuchará en `http://127.0.0.1:8000`

---

## 3. Endpoint para Iniciar una Investigación

### URL y Método

- **URL**: `http://127.0.0.1:8000/research/run`
- **Método**: `POST`
- **Content-Type**: `application/json`

### Schema del Request (ResearchRequest)

```json
{
  "research_id": "string-requiere-minimo-1-caracter",
  "thread_id": "string-requiere-minimo-1-caracter",
  "market": "string-2-200-caracteres",
  "target_segment": "string-2-200-caracteres",
  "objective": "string-5-1000-caracteres",
  "geography": "string-0-120-caracteres (opcional)",
  "language": "es (por defecto)",
  "max_results_per_query": 1-10 (por defecto: 5)
}
```

### Ejemplo de Request JSON

```json
{
  "research_id": "research-argentina-digital-products",
  "thread_id": "thread-001",
  "market": "productos digitales",
  "target_segment": "emprendedores pequeños",
  "objective": "Identificar oportunidades en productos digitales para emprendedores argentinos",
  "geography": "Argentina",
  "language": "es",
  "max_results_per_query": 5
}
```

### Ejecutar la primera investigación con curl

```cmd
curl -X POST http://127.0.0.1:8000/research/run ^
  -H "Content-Type: application/json" ^
  -d "{\"research_id\":\"research-test-001\",\"thread_id\":\"thread-001\",\"market\":\"productos digitales\",\"target_segment\":\"emprendedores pequeños\",\"objective\":\"Identificar oportunidades en productos digitales para emprendedores argentinos\",\"geography\":\"Argentina\",\"language\":\"es\",\"max_results_per_query\":5}"
```

---

## 4. Consultar Resultados de Investigación

### Endpoint de Estado

- **URL**: `http://127.0.0.1:8000/health`
- **Método**: `GET`

**Nota**: El endpoint `/health` solo verifica que el servicio esté vivo. Para consultar resultados de una investigación específica, usa la respuesta del endpoint `/research/run`.

### Estructura de la Respuesta (ResearchResponse)

```json
{
  "research_id": "string",
  "thread_id": "string",
  "status": "completed" | "completed_with_warnings" | "insufficient_evidence",
  "report": {
    "research_id": "string",
    "market": "string",
    "target_segment": "string",
    "objective": "string",
    "status": "completed" | "completed_with_warnings" | "insufficient_evidence",
    "executive_summary": "string",
    "evidence_count": 0,
    "scores": [
      {
        "criterion": "demanda" | "competencia" | "problemas",
        "score": 0-10,
        "rationale": "string explicativo",
        "evidence_count": 0
      }
    ],
    "findings": ["string"],
    "limitations": ["string"],
    "evidence": [
      {
        "area": "demand" | "competitors" | "problems",
        "source": "string",
        "url": "string",
        "title": "string",
        "observation": "string",
        "collected_at": "ISO-8601 datetime",
        "confidence": "low" | "medium" | "high",
        "search_query": "string (opcional)",
        "search_score": float (opcional),
        "published_date": "ISO-8601 (opcional)",
        "favicon": "URL favicon (opcional)",
        "geo_relevance": "argentina" | "regional" | "target_market" | "unknown",
        "source_type": "clasificación de fuente",
        "evidence_type": "tipo de evidencia",
        "relevance_score": float (opcional)
      }
    ]
  },
  "errors": ["lista de errores si ocurrieron"]
}
```

### Detectar Finalización de Investigación

La investigación se completa automáticamente cuando el grafo LangGraph llega al nodo `generate_report`. La respuesta del endpoint `/research/run` contiene el resultado completo.

**Para investigaciones largas**: El endpoint devuelve la respuesta inmediatamente después de que el grafo complete su ejecución (LangGraph es síncrono en este contexto).

---

## 5. Variables de Entorno y Credenciales

### Archivo `.env` del Agent

Ubicación: `C:\Users\sebas\Documents\ProjectTest\data-agent-research-v1\data-agent\agent\.env`

```env
# Ollama (LLM local)
OLLAMA_URL=http://localhost:11434/api/chat
OLLAMA_MODEL=qwen3.5:9b

# Tavily API (opcional - si no hay key, usa DuckDuckGo automáticamente)
TAVILY_API_KEY=your-api-key-here

# PostgreSQL (opcional - MemorySaver por defecto para pruebas)
DATABASE_URL=postgresql://user:password@localhost:5432/name-database-here
```

### Obtener Tavily API Key

1. Ve a https://app.tavily.com/
2. Regístrate y obtén tu API key gratuita
3. Copia la clave en `TAVILY_API_KEY` del archivo `.env`

### DuckDuckGo (sin credenciales)

- **No requiere API key**
- Se usa automáticamente si `TAVILY_API_KEY` no está configurada
- Implementación en `agent/app/services/research/search_provider.py`

---

## 6. Comandos Exactos para Windows

### Secuencia Completa de Prueba End-to-End

```cmd
REM Paso 1: Navegar al directorio del agent
cd C:\Users\sebas\Documents\ProjectTest\data-agent-research-v1\data-agent\agent

REM Paso 2: Copiar plantilla .env (si no existe)
copy .env.example .env

REM Paso 3: Editar .env con tus credenciales
REM - Abre .env en un editor de texto
REM - Añade o modifica TAVILY_API_KEY=your-api-key-here
REM - O deja vacío para usar DuckDuckGo automáticamente

REM Paso 4: Verificar que las dependencias están instaladas
pip list | findstr tavily
pip list | findstr ddgs

REM Paso 5: Iniciar el agent en segundo plano
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

REM (Opcional) Verificar que el servidor está corriendo en otra ventana de cmd
REM curl http://127.0.0.1:8000/health

REM Paso 6: Ejecutar la primera investigación
curl -X POST http://127.0.0.1:8000/research/run ^
  -H "Content-Type: application/json" ^
  -d "{\"research_id\":\"research-test-001\",\"thread_id\":\"thread-001\",\"market\":\"productos digitales\",\"target_segment\":\"emprendedores pequeños\",\"objective\":\"Identificar oportunidades en productos digitales para emprendedores argentinos\",\"geography\":\"Argentina\",\"language\":\"es\",\"max_results_per_query\":5}"

REM Paso 7: Verificar resultados (la respuesta de curl ya contiene los resultados)
```

### Ejecutar con PowerShell

```powershell
# Navegar al directorio
Set-Location C:\Users\sebas\Documents\ProjectTest\data-agent-research-v1\data-agent\agent

# Copiar .env
Copy-Item .env.example .env -ErrorAction SilentlyContinue

# Editar .env (abrir en editor)
notepad .env

# Iniciar el agent
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Ejecutar investigación
$body = @{
    research_id = "research-test-001"
    thread_id = "thread-001"
    market = "productos digitales"
    target_segment = "emprendedores pequeños"
    objective = "Identificar oportunidades en productos digitales para emprendedores argentinos"
    geography = "Argentina"
    language = "es"
    max_results_per_query = 5
} | ConvertTo-Json

Invoke-RestMethod -Uri "http://127.0.0.1:8000/research/run" `
                  -Method POST `
                  -ContentType "application/json" `
                  -Body $body | ConvertTo-Json
```

---

## 7. Verificación de Funcionamiento

### Comprobar que el Agent está Levantado

```cmd
curl http://127.0.0.1:8000/health
```

**Respuesta esperada**:
```json
{
  "service": "agent",
  "status": "healthy"
}
```

### Comprobar que el Proveedor de Búsqueda Funciona

El sistema usará automáticamente:
- **Tavily** si `TAVILY_API_KEY` está configurada
- **DuckDuckGo** si no hay API key (fallback automático)

Para verificar qué proveedor se está usando, revisa los logs de uvicorn o añade logging temporal en `agent/app/services/research/search_provider.py`.

---

## 8. Estructura del Workflow de Investigación

El Research Workflow sigue esta secuencia:

```
POST /research/run
    ↓
ResearchRequest (validación Pydantic)
    ↓
build_research_graph()
    ↓
┌─────────────────────────────────────┐
│ 1. research_planner                 │
│    - Genera plan con consultas       │
│    - Áreas: demand, competitors,     │
│      problems                        │
└─────────────────────────────────────┘
    ↓ (condicional)
┌─────────────────────────────────────┐
│ 2. research_worker (xN en paralelo) │
│    - Ejecuta búsquedas web           │
│    - Usa DuckDuckGo o Tavily         │
│    - Clasifica evidencia             │
│    - Calcula relevancia/confianza    │
└─────────────────────────────────────┘
    ↓
┌─────────────────────────────────────┐
│ 3. aggregate_evidence               │
│    - Agrega todas las evidencias     │
│    - Deduplica por URL base          │
│    - Reporta áreas sin evidencia     │
└─────────────────────────────────────┘
    ↓
┌─────────────────────────────────────┐
│ 4. evaluate_opportunity             │
│    - Calcula puntajes por criterio  │
│    - Genera rationale                │
└─────────────────────────────────────┘
    ↓
┌─────────────────────────────────────┐
│ 5. generate_report                  │
│    - Crea informe final              │
│    - Documenta limitaciones          │
└─────────────────────────────────────┘
    ↓
ResearchResponse (resultado completo)
```

---

## 9. Limitaciones Conocidas

1. **Evaluator**: Siempre agrega "no ventas" al rationale cuando hay evidencia, sin distinguir evidencias con datos de ventas comerciales (limitación pendiente de implementación)

2. **Worker**: Umbral de longitud de 100 caracteres en el body (se analizó en experimentos previos - decisión pendiente basada en datos reales)

3. **Cobertura**: El planner usa consultas deterministas hardcoded por área (demand, competitors, problems)

4. **Puntuaciones**: Miden calidad y cobertura, no demanda comercial real

---

## 10. Recursos Adicionales

- `agent/app/core/config.py`: Configuración del agent
- `agent/app/services/research/search_provider.py`: Implementación de proveedores de búsqueda
- `agent/app/api/routes/research.py`: Endpoint de investigación
- `agent/app/schemas/research.py`: Schemas Pydantic
- `agent/requirements.txt`: Dependencias del agent
- `agent/.env.example`: Plantilla de variables de entorno

---

## 11. Estado Actual del Proyecto

**Fecha**: 4 de diciembre de 2026

**Componentes Verificados**:
- ✓ Agent funciona como servicio independiente
- ✓ Endpoints `/health` y `/research/run` disponibles
- ✓ Proveedores de búsqueda implementados (Tavily y DuckDuckGo)
- ✓ Workflow de investigación con LangGraph
- ✓ Schemas Pydantic para validación

**Componentes Pendientes**:
- ⚠ Validación con datos reales de búsqueda (no ejecutado aún según restricciones del usuario)
- ⚠ Implementación de distinción entre evidencias con/sin datos de ventas comerciales

**Línea de Base Establecida**: Los componentes funcionaron en escenarios evaluados, pero su rendimiento NO está validado para investigaciones reales con datos reales. Las métricas son provisionales.

---

*Esta guía es el punto de partida para ejecutar la primera investigación real del Research Workflow.*
