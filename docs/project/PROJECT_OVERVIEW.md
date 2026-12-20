# Overview del Proyecto - Data Agent v1

## Objetivo

**Data Agent** es un sistema de investigación autónomo diseñado para realizar análisis estructurados mediante workflows paralelos orquestados con LangGraph.

### Propósito principal

Transformar consultas de mercado en investigaciones estructuradas que cubran demanda, competencia y problemas del sector, utilizando búsqueda web automatizada y evaluación basada en evidencia.

---

## Alcance

El proyecto implementa actualmente:

- **Planificación de investigación**: Generación de consultas deterministas por área temática
- **Ejecución paralela**: Búsqueda web simultánea con DuckDuckGo o Tavily
- **Recuperación de información**: Clasificación de resultados por área y cálculo de relevancia
- **Agregación de evidencia**: Deduplicación por URL y combinación de hallazgos
- **Evaluación de oportunidad**: Puntuaciones de calidad y cobertura de investigación
- **Generación de reportes**: Informes estructurados con advertencias sobre limitaciones

---

## Componentes principales

### Backend (Python)

- **Agent core** (`agent/`): Lógica principal del Research Workflow con LangGraph
  - Nodos: `planner`, `workers`, `aggregator`, `evaluator`, `report`
  - Servicios: `search_provider.py` para búsqueda web
- **API REST** (`backend/`): Endpoints para interacción externa (pendiente de verificación)

### Frontend (React + TypeScript)

- **Web app** (`frontend/`): Interfaz de usuario para la aplicación (pendiente de verificación)

### Infraestructura

- **PostgreSQL**: Persistencia de estado del workflow vía checkpointer
- **LangGraph**: Orquestación de workflows paralelos en grafos acíclicos dirigidos
- **FastAPI**: Servidor API backend (pendiente de verificación)
- **Tavily / DuckDuckGo**: Proveedores de búsqueda web
- **Ollama**: Modelos LLM locales (pendiente de verificación de uso activo)

---

## Estructura del repositorio

```
data-agent/
├── agent/              # Agent y workflows de investigación
│   ├── app/           # Código principal del Research Workflow
│   ├── tests/         # Tests del workflow
│   └── requirements.txt
├── backend/           # API y servicios backend (pendiente de verificación)
├── frontend/          # Aplicación web React + TypeScript (pendiente de verificación)
├── resources/         # Recursos del proyecto
└── docs/              # Documentación
    └── ai-context/    # Documentación persistente del proyecto
```

---

## Stack tecnológico

### Backend y Agent
- **Python** - Lenguaje principal
- **LangGraph** - Orquestación de workflows
- **PostgreSQL** - Base de datos para persistencia
- **DuckDuckGo** - Búsqueda web por defecto (vía `ddgs`)
- **Tavily** - API alternativa de búsqueda (opcional)

### Frontend
- **React** - Framework UI (pendiente de verificación)
- **TypeScript** - Tipado estático (pendiente de verificación)
- **Vite** - Bundler y dev server (pendiente de verificación)

---

## Objetivos del proyecto

1. **Mejorar precisión de investigación** mediante clasificación por área temática
2. **Construir workflows confiables** con nodos especializados
3. **Apoyar análisis basado en evidencia** con advertencias sobre limitaciones
4. **Integrar el agente** con una aplicación frontend (pendiente)
5. **Mejorar persistencia** del estado del workflow

---

## Estado actual

El proyecto se encuentra en **desarrollo experimental activo**. Su arquitectura e implementación pueden evolucionar según verificaciones adicionales.

### Enfoque actual

- Verificación de limitaciones del sistema v1
- Documentación persistente en `docs/ai-context/`
- Mejora de calidad de investigación y relevancia de evidencia

---

## Limitaciones conocidas (v1)

- Los resultados requieren **revisión humana** antes de cualquier acción comercial
- No se ejecutan acciones comerciales automáticamente
- La investigación no cubre tendencias históricas, volúmenes absolutos ni datos privados de marketplaces
- Las puntuaciones miden calidad/cobertura de investigación, no demanda/ventas

---

## Documentación relacionada

- [ARCHITECTURE.md](./ARCHITECTURE.md) - Stack tecnológico y arquitectura técnica
- [DECISIONS.md](./DECISIONS.md) - Decisiones técnicas acordadas
- [WORKFLOW_AUDIT_STATUS.md](../research/WORKFLOW_AUDIT_STATUS.md) - Estado actual de auditoría del Research Workflow

---

*Última actualización: 3 de diciembre de 2026*
