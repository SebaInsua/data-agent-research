# Propuesta arquitectónica de ResearchFlow AI

**Estado**: Propuesta arquitectónica — No implementado  
**Fecha**: 11 diciembre 2026  
**Relación**: Evolución del Data Agent v1 hacia un sistema productivo completo  

---

## Nota sobre el alcance de esta documentación

Esta propuesta describe la **dirección arquitectónica** para convertir el prototipo experimental "Data Agent" en ResearchFlow AI, un producto viable. Contiene recomendaciones y decisiones pendientes que están fuera del scope de la inspección realizada actualmente. El sistema observado es experimental; las secciones marcadas como "Propuesta" o "Futuro" **no son funcionalidades implementadas**, sino elementos planificados para futuras iteraciones.

---

## Visión General del Producto

**ResearchFlow AI** es una plataforma de investigación autónoma que permite a los usuarios solicitar análisis profundos sobre mercados, segmentos geográficos o nichos específicos, recibiendo en respuesta investigaciones estructuradas basadas en evidencia verificable.

### Valor central
- Investigación profunda con trazabilidad completa
- Evidencia vinculada y verificable
- Iteración controlada mediante aprobaciones humanas explícitas
- Ejecución segura tras validación humana de conclusiones

### Casos de uso principales
- Análisis de oportunidades de mercado en nichos geográficos
- Evaluación de problemas no resuertos en segmentos específicos
- Identificación de competidores y positioning potencial
- Generación de evidencias para decisiones de inversión o desarrollo

---

## Arquitectura Propuesta

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                              ResearchFlow AI                                 │
│                                                                              │
│  ┌────────────────────────────────────────────────────────────────────────┐ │
│  │                         Backend (Orquestador/Product Owner)            │ │
│  │  • Gestión de jobs y conversaciones                                    │ │
│  │  • Persistencia de estado empresarial (PostgreSQL)                     │ │
│  │  • Control de versiones de Research Artifact                           │ │
│  │  • API REST para clientes                                              │ │
│  └────────────────────────────────────────────────────────────────────────┘ │
│                              │                                               │
│                              ▼                                               │
│  ┌────────────────────────────────────────────────────────────────────────┐ │
│  │                      Research Artifact (VX.Y.Z)                        │ │
│  │  • Documento versionado de investigación                               │ │
│  │  • Estado: draft → approved → executing → completed                    │ │
│  │  • Contenido: conclusiones + evidencias vinculadas                     │ │
│  └────────────────────────────────────────────────────────────────────────┘ │
│                              │                                               │
│         ┌────────────────────┼────────────────────┐                         │
│         ▼                    ▼                    ▼                         │
│  ┌───────────────┐    ┌───────────────┐    ┌───────────────┐                │
│  │ Data Agent    │    │ Execution     │    │   User        │                │
│  │ (Research)    │    │ Agent (Futuro)│    │   Approval    │                │
│  └───────────────┘    └───────────────┘    └───────────────┘                │
│                                                                              │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Responsabilidades por Componente

### Backend (Orquestador / Product Owner)

**Responsabilidades actuales:**
- Persistencia de jobs y conversaciones mediante FastAPI
- Gestión de estado básico de jobs (`processing`, `needs_clarification` — solicitud de aclaración existente, `plan_ready`, `rejected`) 
- API para interacción externa
- Integración con Data Agent vía `DataAgentClient`

**Distinción crítica:** El estado `needs_clarification` actual es una **intervención de aclaración durante el workflow**, NO una aprobación binaria del Research Artifact. No existe en la implementación actual un mecanismo de aprobación formal de una versión exacta del artifact para ejecución.

**Evolución propuesta:**
- **Gestión del ciclo de vida completo del Research Artifact**: versionado explícito, estados formales (draft, approved, executing, completed)
- **Aprobación humana controlada**: flujo donde el usuario aprueba una versión exacta del artifact antes de su ejecución
- **Orquestación entre agentes**: coordinar Data Agent (investigación) y Execution Agent (ejecución futura)
- **Persistencia PostgreSQL como estado empresarial canónico**: jobs, conversaciones, artifacts versionados
- **Gestión de objetos grandes en storage inmutable**: almacenamiento de artifacts completos (PostgreSQL referencia, blob en storage)
- **Control de costos e idempotencia**: mecanismos para prevenir duplicación y controlar gasto operativo

**APIs propuestas:**
- `POST /jobs` — Crear job de investigación con parámetros (market, segment, geography)
- `GET /jobs/{id}` — Obtener estado y progreso del job
- `PUT /jobs/{id}/artifact/version/{versionId}/approve` — Aprobar versión específica del artifact para ejecución
- `POST /execution-requests` — Solicitar ejecución basada en artifact ID + version
- `GET /artifacts` — Listar artifacts históricos con sus versiones

---

### Data Agent (Agente de Investigación)

**Responsabilidades actuales:**
- Planificación de investigación determinista (consultas hardcoded por área)
- Ejecución paralela de búsquedas web (DuckDuckGo, Tavily)
- Clasificación de evidencia por tipo (demand, competitors, problems)
- Agregación y deduplicación de hallazgos
- Evaluación de calidad/cobertura de investigación
- Generación de informe estructurado con advertencias

**Componentes verificados:**
1. **Planner**: Lista hardcoded de consultas (`build_research_plan()`) por área temática
2. **Workers**: Ejecución paralela de búsquedas web → clasificación + relevancia
3. **Aggregator**: Deduplicación por URL, combinación de hallazgos
4. **Evaluator**: Cálculo de puntuaciones (confianza, geo_relevance, diversidad de dominios)
5. **Report**: Generación de informe con estados (`completed`, `completed_with_warnings`, `insufficient_evidence`)

**Responsabilidades propuestas:**
- **Generación de Research Artifact estructurado**: salida formateada con conclusiones + evidencias vinculadas por URL
- **Checkpoints privados vía PostgreSQL**: estado intermedio del workflow (LangGraph checkpointer)
- **Proveniencia de evidencias**: metadatos sobre fuente, timestamp, calidad de cada evidencia
- **Solicitud de aclaraciones proactiva**: cuando el contexto es insuficiente para investigación adecuada

**Esquemas existentes de investigación:**
- `request`: Parámetros iniciales de investigación (market, segment, geography)
- `report`: Resultado estructurado con conclusiones y estado
- `evidence`: Evidencias vinculadas con fuentes y clasificación por área

---

### Execution Agent (Futuro — No implementado)

**Responsabilidades propuestas:**
- Ejecución controlada de acciones comerciales basadas en artifact aprobado
- Implementación de campañas, landing pages, tests A/B según investigación validada
- Seguimiento de métricas post-ejecución y cierre del loop de feedback
- Integraciones externas (email marketing, ads platforms, analytics)

**Estado:** Pendiente de definición arquitectónica — fuera del scope actual.

---

## Comunicación mediante Research Artifact

El **Research Artifact** es el contrato central entre investigación y ejecución:

### Estructura propuesta (versionado: `vX.Y.Z`)
```yaml
artifact_id: "artifact-uuid"
version: "v1.2.0"  # Incremento semántico tras cada iteración
timestamp: "2026-12-11T14:30:00Z"

state: draft | approved | executing | completed

request_context:
  market: "plant-based-dairy"
  segment: "vegan-cheese"
  geography: "Argentina"

conclusions:
  - conclusion_id: "c-001"
    statement: "El segmento de vegan cheese tiene baja competencia local en Argentina."
    confidence: 0.85
    area: demand

evidence:
  - evidence_id: "e-001"
    url: "https://example.com/market-data"
    type: web_search
    area: demand
    relevance_score: 0.92
    snippet: "El mercado de alternativas vegetales en Argentina crece 45% anual..."
    provenance:
      source: "DuckDuckGo search results (snippet only)"
      retrieved_at: "2026-12-11T14:25:00Z"
      processing: "LangGraph worker classification"

metadata:
  research_duration_seconds: 180
  searches_executed: 15
  sources_referenced: 12
  evaluator_scores:
    confidence: 0.78
    geo_relevance: 0.91
    domain_diversity: 0.67

warnings:
  - "Investigación basada en snippets de búsqueda web, no descarga de contenido completo"
  - "Puntuaciones miden calidad/cobertura, no predicción de demanda/ventas"
  - "Requiere revisión humana antes de cualquier acción comercial"

approved_by: null | "user-uuid"
approved_at: null | "2026-12-11T14:35:00Z"
execution_status: pending | executing | completed | failed
```

---

## Persistencia, Versionado y Aprobación Humana

### Modelo de datos PostgreSQL (propuesto)

**Tablas principales:**

```sql
-- Jobs de investigación
CREATE TABLE jobs (
  id UUID PRIMARY KEY,
  request_json JSONB NOT NULL,  -- market, segment, geography
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Conversaciones con el usuario
CREATE TABLE conversations (
  id UUID PRIMARY KEY,
  job_id UUID REFERENCES jobs(id),
  message_json JSONB NOT NULL,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Artifacts versionados
CREATE TABLE research_artifacts (
  id UUID PRIMARY KEY,
  job_id UUID REFERENCES jobs(id),
  version TEXT NOT NULL,  -- "v1.0.0", "v1.1.0", etc.
  content_json JSONB NOT NULL,  -- artifact completo estructurado
  state TEXT NOT NULL CHECK (state IN ('draft', 'approved', 'executing', 'completed')),
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Aprobaciones humanas
CREATE TABLE artifact_approvals (
  id UUID PRIMARY KEY,
  artifact_id UUID REFERENCES research_artifacts(id),
  approved_by_user UUID NOT NULL,
  approved_at TIMESTAMPTZ DEFAULT NOW(),
  review_notes TEXT
);

-- Ejecuciones posteriores (future)
CREATE TABLE execution_requests (
  id UUID PRIMARY KEY,
  artifact_id UUID REFERENCES research_artifacts(id),
  version_id UUID REFERENCES research_artifacts(id),
  status TEXT NOT NULL,
  result_json JSONB,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
```

### Flujo de aprobación humana propuesto:

> ⚠️ **NOTA**: Este flujo **no está implementado**. La implementación actual solo soporta `needs_clarification` como intervención durante el workflow, sin aprobación formal del artifact.

1. **Draft inicial**: Data Agent genera primera versión del artifact (v1.0.0) con estado `draft`
2. **Revisión por usuario**: Usuario consulta artifact vía API, revisa conclusiones + evidencias
3. **Aprobación explícita**: Usuario solicita `PUT /artifacts/{artifactId}/approve?v=v1.0.0` → se registra aprobación
4. **Estado actualizado**: Artifact cambia a `approved`, listo para ejecución controlada
5. **Ejecución solicitada**: Cliente llama `POST /execution-requests?artifact_id={id}&version={v}`  
6. **Tracking post-ejecución**: Execution Agent (futuro) ejecuta acciones y registra resultados

---

## Estrategia de Implementación por Etapas

### Etapa 1: Fortalecer persistencia y versionado (High priority — scope del backend actual)
- [ ] Implementar esquema PostgreSQL para artifacts versionados
- [ ] Agregar endpoints API para gestión completa de jobs y artifacts
- [ ] Integrar almacenamiento inmutable para artifacts completos (Object Storage / S3-compatible)
- [ ] Mecanismos de idempotencia en creación de jobs

### Etapa 2: Formalizar aprobación humana y clarificaciones
- [ ] Flujo API `POST /jobs/{id}/request-clarification` — extensión del mecanismo existente (`needs_clarification`) con soporte estructurado para solicitudes de contexto adicional
- [ ] Endpoint `PUT /artifacts/{id}/approve` con auditoría completa (user, timestamp, review_notes) — **NUEVO**, NO implementado actualmente
- [ ] Interfaz de revisión de artifact para humanos (frontend existente puede necesitar extensión)

### Etapa 3: Comunicación entre servicios escalable
- [ ] Transición de `DataAgentClient` a sistema orientado a eventos (Queue + Outbox pattern)
- [ ] Buffer de jobs pending para evitar saturación del Data Agent
- [ ] Idempotencia en llamadas inter-servicios

### Etapa 4: Execution Agent y cierre del loop
- [ ] Definición de capacidades del Execution Agent (acciones ejecutables)
- [ ] Integraciones externas (email, ads, analytics platforms)
- [ ] Tracking de métricas post-ejecución → feedback a Data Agent

---

## Decisiones Pendientes

### Arquitectura de comunicación entre servicios
- **Opción A**: HTTP REST puro (estado actual: `DataAgentClient`)
  - ✓ Simple, debuggeable, sin infraestructura adicional
  - ✗ Acoplamiento temporal, menos resiliente a picos
- **Opción B**: Queue durable + Outbox pattern (Kafka / RabbitMQ / SQS)
  - ✓ Desacopla servicios, buffer para escalamiento, mayor resiliencia
  - ✗ Mayor complejidad operativa, requiere infraestructura adicional
- **Decisión pendiente**: Basada en escala esperada y SLAs de respuesta

### Estrategia de storage para artifacts
- **Opción A**: JSONB en PostgreSQL (simple, ACID, backups nativos)
  - ✓ Operación simple, transaccional con otros datos empresariales
  - ✗ Puede escalar mal si artifacts crecen mucho
- **Opción B**: Object Storage (S3-compatible) + Referencia en DB
  - ✓ Escalabilidad para contenido grande, costos reducidos
  - ✗ Doble sistema de backup, consistencia eventual posible
- **Decisión pendiente**: Tamaño estimado promedio de artifacts y SLAs de durabilidad

### Modelado de aprobaciones humanas
- **Opción A**: Single approval (un usuario aprueba una vez)
  - ✓ Simple, adecuado para sistemas de baja confianza requerida
  - ✗ No captura necesidad de múltiples stakeholders en enterprise
- **Opción B**: Multi-stage approval workflow (requerimiento humano explícito configurable)
  - ✓ Flexible, escalable a enterprise con compliance requirements
  - ✗ Complejidad añadida, mayor superficie de configuración
- **Decisión pendiente**: Escenario objetivo (individual vs. equipo vs. enterprise regulated)

### Límite de confianza mínima para auto-ejecución
- **Pregunta**: ¿Qué puntuación mínima del Evaluator justifica ejecución sin revisión humana?
  - Actual: `null` — toda ejecución requiere aprobación humana explícita
  - Opción futura: Threshold configurable (ej. 0.85) → posible auto-ejecución bajo condiciones
- **Decisión pendiente**: Policy de riesgo acceptable para el producto

### Estrategia de evidencias: Blob vs. Reference
- **Opción A**: Store completo HTML/JSON en Object Storage, reference en artifact JSON
  - ✓ Preserva contenido original, útil para auditoría futura
  - ✗ Almacenamiento más costoso, procesamiento adicional al descargar
- **Opción B**: Solo snippets + URL (estado actual) + provenance metadata
  - ✓ Mínimo storage, acceso rápido a fuentes externas live
  - ✗ Si fuente desaparece, evidencia perdida; no capturan contexto completo
- **Decisión pendiente**: Trade-off entre integridad de evidencia y costo operacional

---

## Diferenciación Clara: Existente vs. Propuesto vs. Futuro

| Funcionalidad | Estado Actual (v1) | Propuesta (ResearchFlow AI) | Futuro |
|---------------|-------------------|----------------------------|--------|
| **Planificación de investigación** | Consultas hardcoded deterministas | Mismo núcleo, extensible vía LLM configurado | Planificación adaptativa con feedback histórico |
| **Búsqueda web** | DuckDuckGo (snippets), Tavily (opcional) | Mismos providers, provenance metadata ampliada | Integración con fuentes pagadas / APIs enterprise |
| **Persistencia básica** | PostgreSQL via LangGraph checkpointer | Jobs, conversations, artifacts versionados en DB canónica | Escalado automático de storage según volumen |
| **Evaluación de calidad** | Puntuaciones de cobertura/confianza | Mismas métricas + integración con historial de execution outcomes | Aprendizaje automático de thresholds óptimos |
| **Artifacts versionados** | No existe | Sí — estructura YAML proposal, versionado semántico | Diff automático entre versiones, visualización comparativa |
| **Aprobación humana explícita** | No existe (advertencias solo) | Flujo API con auditoría completa (`artifact_approvals` table) | Multi-stakeholder workflows configurable |
| **Execution Agent** | No existe | Defining scope + architecture | Implementado + integrations externas |
| **Comunicación inter-servicios** | HTTP REST (`DataAgentClient`) | Transición gradual a Queue + Outbox pattern | Event-driven con retry policies, dead-letter queues |
| **Control de costos e idempotencia** | No existe | Mecanismos en backend para evitar duplicación y tracking | Cost allocation por cliente/job type, budget alerts |

---

## Notas Finales y Recomendaciones

### Principios arquitectónicos a seguir:
1. **Separación de responsabilidades clara**: Backend orquesta, Data Agent investiga, Execution Agent ejecuta (futuro)
2. **State machine explícita para Research Artifact**: draft → approved → executing → completed con transiciones controladas
3. **PostgreSQL como fuente de verdad empresarial**: Jobs, conversaciones, artifacts versionados en DB relacional
4. **Checkpoints privados por agente**: PostgreSQL checkpointer de LangGraph permanece privado e interno a cada agente
5. **Proveniencia inmutable de evidencias**: Cada evidencia debe trazar su origen y procesamiento

### Riesgos conocidos:
- **Dependencia externa (búsqueda web)**: Snippets limitados; fuentes externas pueden desaparecer o cambiar
- **Escalabilidad HTTP inter-servicios**: `DataAgentClient` puede saturarse bajo alto volumen — planificar transición a queue durable
- **Complejidad de aprobaciones humanas**: Flujo de aprobación requiere UX cuidadosa para no friccionar el proceso

### Próximos pasos recomendados:
1. Implementar esquema PostgreSQL propuesto para artifacts versionados (Etapa 1)
2. Definir política de riesgo acceptable para auto-ejecución (decision pendiente)
3. Evaluar trade-offs storage vs. referencias para evidencias (decision pendiente)
4. Documentar API contracts formalmente antes de implementar Execution Agent

---

*Esta propuesta arquitectónica deriva del análisis realizado sobre Data Agent v1 y extiende sus capacidades hacia un producto completo. Todos los elementos marcados como "propuesta" o "futuro" requieren implementación adicional.*
